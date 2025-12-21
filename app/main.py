from fastapi import FastAPI, Request, Depends, Form, HTTPException, status, Response
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session, joinedload
import secrets
from datetime import datetime, timedelta
import os
from typing import Optional
from app.database import get_db, engine
from app import models
from app.routes import xml_assignments
from fastapi import UploadFile, File
import boto3
from botocore.client import Config

import shutil
import uuid
import xml.etree.ElementTree as ET

# Создаем таблицы в БД
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Учебный форум",
    version="1.0.0"
)

app.include_router(xml_assignments.router)

# Подключаем статические файлы и шаблоны
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# Простая система аутентификации (в памяти)
active_sessions = {}


def get_current_user(request: Request):
    user_id = request.cookies.get("user_id")
    return active_sessions.get(user_id)

# Функция для подключения к Yandex Object Storage
def get_s3_client():
    return boto3.client(
        's3',
        endpoint_url='https://storage.yandexcloud.net',
        aws_access_key_id=os.getenv('YC_ACCESS_KEY_ID'),
        aws_secret_access_key=os.getenv('YC_SECRET_ACCESS_KEY'),
        config=Config(signature_version='s3v4')
    )

# Эндпоинт для скачивания XML файла
@app.get("/download-xml/{xml_id}")
async def download_xml(
    xml_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Скачивание XML файла из Yandex Object Storage
    """
    # 1. Проверяем авторизацию
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    
    # 2. Находим файл в базе данных
    xml_assignment = db.query(models.XMLAssignment).filter(
        models.XMLAssignment.id == xml_id,
        models.XMLAssignment.user_id == user.id  # Важно: проверяем владельца
    ).first()
    
    if not xml_assignment:
        raise HTTPException(status_code=404, detail="Файл не найден")
    
    # 3. Проверяем наличие cloud_url
    if not xml_assignment.cloud_url:
        raise HTTPException(status_code=404, detail="Файл отсутствует в облачном хранилище")
    
    try:
        # 4. Извлекаем ключ файла из URL (например: forum-xml-files/assigment_example.xml)
        # cloud_url: https://storage.yandexcloud.net/forum-xml-files/assigment_example.xml
        bucket_name = os.getenv('YC_BUCKET_NAME', 'forum-xml-files')
        
        # Получаем имя файла из URL
        file_key = xml_assignment.cloud_url.split(f"https://storage.yandexcloud.net/{bucket_name}/")[-1]
        
        # 5. Создаем клиент S3
        s3_client = get_s3_client()
        
        # 6. Получаем файл из Object Storage как поток
        response = s3_client.get_object(
            Bucket=bucket_name,
            Key=file_key
        )
        
        # 7. Создаем StreamingResponse для скачивания
        return StreamingResponse(
            content=response['Body'].iter_chunks(),
            media_type='application/xml',
            headers={
                'Content-Disposition': f'attachment; filename="{xml_assignment.original_name}"',
                'Content-Length': str(response['ContentLength'])
            }
        )
        
    except Exception as e:
        # Логируем ошибку для отладки
        print(f"Ошибка при скачивании файла: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Ошибка при скачивании файла: {str(e)}"
        )


# Дополнительный эндпоинт для просмотра деталей (JSON для отладки)
@app.get("/api/xml-details/{xml_id}")
async def api_xml_details(xml_id: int, request: Request, db: Session = Depends(get_db)):
    """
    Получение деталей XML файла в формате JSON
    """
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    
    xml_assignment = db.query(models.XMLAssignment).filter(
        models.XMLAssignment.id == xml_id,
        models.XMLAssignment.user_id == user.id
    ).first()
    
    if not xml_assignment:
        raise HTTPException(status_code=404, detail="Файл не найден")
    
    return {
        "id": xml_assignment.id,
        "title": xml_assignment.title,
        "description": xml_assignment.description,
        "student": xml_assignment.student,
        "subject": xml_assignment.subject,
        "filename": xml_assignment.original_name,
        "cloud_url": xml_assignment.cloud_url,
        "upload_date": xml_assignment.upload_date,
        "file_size": xml_assignment.file_size
    }

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request)

    # Получаем темы с авторами и сообщениями
    if user:
        topics = db.query(models.Topic).options(
            joinedload(models.Topic.author),
            joinedload(models.Topic.posts).joinedload(models.Post.author)
        ).all()
    else:
        topics = db.query(models.Topic).filter(models.Topic.is_public == True).options(
            joinedload(models.Topic.author),
            joinedload(models.Topic.posts).joinedload(models.Post.author)
        ).all()

    # Для обратной совместимости оставляем posts
    if user:
        posts = db.query(models.Post).options(joinedload(models.Post.author)).all()
    else:
        posts = db.query(models.Post).filter(models.Post.is_public == True).options(
            joinedload(models.Post.author)).all()

    # НОВАЯ ЛОГИКА: Формируем данные для задания
    assignment_data = {}
    
    if user:
        # Ищем активный XML файл пользователя
        active_xml = db.query(models.XMLAssignment).filter(
            models.XMLAssignment.user_id == user.id,
            models.XMLAssignment.is_active == True
        ).first()
        
        if active_xml:
            # Отображаем активный XML пользователя
            assignment_data = {
                "assignment_type": "user_xml",
                "xml_id": active_xml.id,
                "title": active_xml.title or "Без названия",
                "description": active_xml.description or "",
                "student_name": active_xml.student or user.username,
                "subject": active_xml.subject or "Не указан",
                "requirements": active_xml.requirements or "Не указаны",
                "input_data": active_xml.input_data or "Не указаны",
                "result": active_xml.result or "Не указан",
                "message": f"Это ваш персональный XML файл. Загружен {active_xml.upload_date.strftime('%d.%m.%Y')}."
            }
        else:
            # Нет активного XML - показываем стартовый шаблон
            assignment = db.query(models.LabWork).first()
            if not assignment:
                # Создаем дефолтный шаблон
                assignment = models.LabWork(
                    title="Учебный форум - Лабораторная работа",
                    description="Добро пожаловать на учебный форум! Загрузите свой XML файл с заданием.",
                    student_name="Пономарев Дмитрий Андреевич",
                    subject="Виртуализация и облачные хранилища",
                    requirements="1. Изучите возможности форума\n2. Загрузите свой XML файл\n3. Работайте с заданиями",
                    input_data="Инструкция по использованию доступна в разделе управления XML",
                    result="Полнофункциональный учебный форум с облачной интеграцией"
                )
                db.add(assignment)
                db.commit()
                db.refresh(assignment)
            
            assignment_data = {
                "assignment_type": "default",
                "title": assignment.title,
                "description": assignment.description,
                "student_name": assignment.student_name,
                "subject": assignment.subject,
                "requirements": assignment.requirements or "",
                "input_data": assignment.input_data or "",
                "result": assignment.result or "",
                "message": "У вас нет активного XML файла. <a href='/edit-assignment'>Загрузите свой XML файл</a>, чтобы он отображался здесь."
            }
    else:
        # Неавторизованный пользователь - стартовый шаблон
        assignment = db.query(models.LabWork).first()
        if not assignment:
            # Создаем дефолтный шаблон
            assignment = models.LabWork(
                title="Учебный форум - Лабораторная работа",
                description="Добро пожаловать на учебный форум! Для работы с заданиями необходимо авторизоваться.",
                student_name="Пономарев Дмитрий Андреевич",
                subject="Виртуализация и облачные хранилища",
                requirements="1. Зарегистрируйтесь или войдите в систему\n2. Загрузите XML файл с заданием\n3. Работайте с форумом",
                input_data="Примеры XML файлов можно найти в разделе управления заданиями",
                result="Освоение технологий веб-разработки и облачных хранилищ"
            )
            db.add(assignment)
            db.commit()
            db.refresh(assignment)
        
        assignment_data = {
            "assignment_type": "default",
            "title": assignment.title,
            "description": assignment.description,
            "student_name": assignment.student_name,
            "subject": assignment.subject,
            "requirements": assignment.requirements or "",
            "input_data": assignment.input_data or "",
            "result": assignment.result or "",
            "message": "Для работы с заданиями <a href='/login'>войдите</a> или <a href='/register'>зарегистрируйтесь</a>."
        }

    return templates.TemplateResponse("index.html", {
        "request": request,
        "user": user,
        "topics": topics,
        "posts": posts,
        "assignment": assignment_data  # Передаем новую структуру данных
    })



@app.get("/upload-xml")
async def upload_xml_page(request: Request):
    """Страница загрузки XML файлов"""
    return templates.TemplateResponse("upload_xml.html", {"request": request})


#@app.get("/health")
#async def health_check():
#   return {"status": "healthy", "message": "Форум работает!", "database": "SQLite"}


@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@app.post("/register")
async def register_user(
        request: Request,
        username: str = Form(...),
        email: str = Form(...),
        password: str = Form(...),
        remember_me: bool = Form(False),
        db: Session = Depends(get_db)
):
    # Проверяем, нет ли пользователя с таким именем
    existing_user = db.query(models.User).filter(models.User.username == username).first()
    if existing_user:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Пользователь с таким именем уже существует"
        })

    # Создаем пользователя
    user = models.User(username=username, email=email, hashed_password=password)
    db.add(user)
    db.commit()
    db.refresh(user)

    # Создаем сессию
    session_id = secrets.token_urlsafe(16)
    active_sessions[session_id] = user

    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    if remember_me:
        response.set_cookie(key="user_id", value=session_id, max_age=30 * 24 * 60 * 60)
    else:
        response.set_cookie(key="user_id", value=session_id)
    return response


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@app.post("/login")
async def login_user(
        request: Request,
        username: str = Form(...),
        password: str = Form(...),
        remember_me: bool = Form(False),
        db: Session = Depends(get_db)
):
    user = db.query(models.User).filter(models.User.username == username).first()
    if not user or user.hashed_password != password:
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Неверное имя пользователя или пароль"
        })

    # Создаем сессию
    session_id = secrets.token_urlsafe(16)
    active_sessions[session_id] = user

    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    if remember_me:
        response.set_cookie(key="user_id", value=session_id, max_age=30 * 24 * 60 * 60)
    else:
        response.set_cookie(key="user_id", value=session_id)
    return response


@app.post("/logout")
async def logout_user(request: Request):
    user_id = request.cookies.get("user_id")
    if user_id in active_sessions:
        del active_sessions[user_id]

    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(key="user_id")
    return response


@app.get("/create-topic", response_class=HTMLResponse)
async def create_topic_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login")
    return templates.TemplateResponse("create_topic.html", {"request": request})


@app.post("/create-topic")
async def create_topic(
        request: Request,
        title: str = Form(...),
        description: str = Form(...),
        is_public: str = Form("off"),  # По умолчанию выключено
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    # Правильная обработка чекбокса
    # Если чекбокс отмечен - будет "on", если нет - будет "off" (значение по умолчанию)
    is_public_bool = (is_public == "on")

    print(f"Creating topic: {title}, is_public: {is_public_bool}")  # Для отладки

    topic = models.Topic(
        title=title,
        description=description,
        is_public=is_public_bool,
        author_id=user.id
    )
    db.add(topic)
    db.commit()
    db.refresh(topic)

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/create-post")
async def create_post(
        request: Request,
        content: str = Form(...),
        topic_id: int = Form(...),
        is_public: str = Form("off"),  # По умолчанию выключено
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    # Проверяем, существует ли тема
    topic = db.query(models.Topic).filter(models.Topic.id == topic_id).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    # Правильная обработка чекбокса
    is_public_bool = (is_public == "on")

    print(f"Creating post for topic {topic_id}, is_public: {is_public_bool}")  # Для отладки

    post = models.Post(
        content=content,
        topic_id=topic_id,
        is_public=is_public_bool,
        author_id=user.id
    )
    db.add(post)
    db.commit()
    db.refresh(post)

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


# Эндпоинт для отладки - просмотр всех данных
@app.get("/debug-data")
async def debug_data(db: Session = Depends(get_db)):
    topics = db.query(models.Topic).all()
    posts = db.query(models.Post).all()

    result = {
        "topics": [
            {"id": t.id, "title": t.title, "is_public": t.is_public, "author_id": t.author_id}
            for t in topics
        ],
        "posts": [
            {"id": p.id, "content": p.content[:50], "is_public": p.is_public, "topic_id": p.topic_id}
            for p in posts
        ]
    }
    return result

@app.get("/debug", response_class=HTMLResponse)
async def debug_page(request: Request, db: Session = Depends(get_db)):
    topics = db.query(models.Topic).all()
    posts = db.query(models.Post).all()
    return templates.TemplateResponse("debug.html", {
        "request": request,
        "topics": topics,
        "posts": posts
    })


# Добавляем в main.py после существующих эндпоинтов

@app.post("/edit-topic/{topic_id}")
async def edit_topic(
        request: Request,
        topic_id: int,
        title: str = Form(...),
        description: str = Form(...),
        is_public: str = Form("off"),
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    topic = db.query(models.Topic).filter(models.Topic.id == topic_id).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    # Проверяем, что пользователь - автор темы или админ
    if topic.author_id != user.id and not user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to edit this topic")

    topic.title = title
    topic.description = description
    topic.is_public = (is_public == "on")
    db.commit()

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/delete-topic/{topic_id}")
async def delete_topic(
        request: Request,
        topic_id: int,
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    topic = db.query(models.Topic).filter(models.Topic.id == topic_id).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    # Проверяем, что пользователь - автор темы или админ
    if topic.author_id != user.id and not user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to delete this topic")

    # Удаляем все сообщения в теме
    db.query(models.Post).filter(models.Post.topic_id == topic_id).delete()
    db.delete(topic)
    db.commit()

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/edit-post/{post_id}")
async def edit_post(
        request: Request,
        post_id: int,
        content: str = Form(...),
        is_public: str = Form("off"),
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    post = db.query(models.Post).filter(models.Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    # Проверяем, что пользователь - автор сообщения или админ
    if post.author_id != user.id and not user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to edit this post")

    post.content = content
    post.is_public = (is_public == "on")
    db.commit()

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/delete-post/{post_id}")
async def delete_post(
        request: Request,
        post_id: int,
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    post = db.query(models.Post).filter(models.Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    # Проверяем, что пользователь - автор сообщения или админ
    if post.author_id != user.id and not user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to delete this post")

    db.delete(post)
    db.commit()

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


# Эндпоинты для работы с заданием лабораторной работы
@app.get("/edit-assignment")
async def edit_assignment_page(
    request: Request,
    db: Session = Depends(get_db),
    message: Optional[str] = None,
    error: Optional[str] = None
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login")
    
    # Получаем файлы ТОЛЬКО текущего пользователя
    xml_files = db.query(models.XMLAssignment).filter(
        models.XMLAssignment.user_id == user.id
    ).order_by(models.XMLAssignment.upload_date.desc()).all()
    
    # Определяем, есть ли у пользователя активный XML
    display_status = "default"  # По умолчанию - стартовый шаблон
    active_xml = None
    
    active_xml = db.query(models.XMLAssignment).filter(
        models.XMLAssignment.user_id == user.id,
        models.XMLAssignment.is_active == True
    ).first()
    
    if active_xml:
        display_status = "user_xml"
    
    # Стартовый шаблон (LabWork) - для формы редактирования
    assignment = db.query(models.LabWork).first()
    
    # Если нет стартового шаблона, создаем пустой
    if not assignment:
        assignment = models.LabWork(
            title="Учебный форум - Лабораторная работа",
            description="Добро пожаловать на учебный форум!",
            student_name="Пономарев Дмитрий Андреевич",
            subject="Виртуализация и облачные хранилища",
            requirements="",
            input_data="",
            result=""
        )
    
    return templates.TemplateResponse("edit_assignment.html", {
        "request": request,
        "user": user,
        "xml_files": xml_files,
        "assignment": assignment,
        "display_status": display_status,  # Добавляем статус отображения
        "active_xml": active_xml,          # Добавляем активный XML
        "message": message,
        "error": error
    })


@app.post("/update-assignment")
async def update_assignment(
    request: Request,
    title: str = Form(...),
    description: str = Form(...),
    student_name: str = Form(...),
    subject: str = Form(...),
    requirements: str = Form(""),  # Делаем необязательными
    input_data: str = Form(""),    # Делаем необязательными
    result: str = Form(""),        # Делаем необязательными
    db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    
    # Очищаем текст от лишних пробелов
    title = title.strip()
    description = description.strip()
    subject = subject.strip()
    requirements = requirements.strip()
    input_data = input_data.strip()
    result = result.strip()
    
    # Если поля пустые, устанавливаем значения по умолчанию
    if not input_data:
        input_data = "Не указаны"
    if not result:
        result = "Не указан"
    
    assignment = db.query(models.LabWork).first()
    if not assignment:
        assignment = models.LabWork()
        db.add(assignment)
    
    # Всегда используем фиксированное имя студента
    assignment.title = title
    assignment.description = description
    assignment.student_name = "Пономарев Дмитрий Андреевич"  # Фиксированное значение
    assignment.subject = subject
    assignment.requirements = requirements if requirements else "Не указаны"
    assignment.input_data = input_data
    assignment.result = result
    
    db.commit()
    
    return RedirectResponse(
        url="/edit-assignment?message=Основное задание успешно обновлено",
        status_code=status.HTTP_303_SEE_OTHER
    )


@app.post("/upload-xml")
async def upload_xml(
    request: Request,
    xml_file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    
    print(f"DEBUG: Начало загрузки файла {xml_file.filename}")
    
    # Проверяем что файл XML
    if not xml_file.filename.endswith('.xml'):
        return templates.TemplateResponse("edit_assignment.html", {
            "request": request,
            "assignment": db.query(models.LabWork).first(),
            "user": user,
            "xml_files": db.query(models.XMLAssignment).filter(
                models.XMLAssignment.user_id == user.id
            ).all(),
            "error": "Файл должен быть в формате XML"
        })
    
    try:
        # Читаем содержимое файла
        content = await xml_file.read()
        print(f"DEBUG: Размер файла: {len(content)} байт")
        
        # Генерируем уникальное имя файла ДО его использования
        import uuid
        unique_filename = f"{uuid.uuid4()}_{xml_file.filename}"
        print(f"DEBUG: Сгенерировано имя файла: {unique_filename}")
        
        # Сохраняем локально для отладки
        local_filename = f"/tmp/{unique_filename}"
        with open(local_filename, "wb") as f:
            f.write(content)
        print(f"DEBUG: Файл сохранен локально: {local_filename}")
        
        # Парсим XML
        import xml.etree.ElementTree as ET
        tree = ET.parse(local_filename)
        root = tree.getroot()
        
        # Извлекаем данные из XML
        title = root.find('title').text if root.find('title') is not None else "Без названия"
        description = root.find('description').text if root.find('description') is not None else ""
        student = root.find('student_name').text if root.find('student_name') is not None else user.username
        subject = root.find('subject').text if root.find('subject') is not None else "Не указан"
        
        # Для требований и входных данных собираем все элементы
        requirements = ""
        if root.find('requirements') is not None:
            req_items = []
            for req in root.find('requirements').findall('requirement'):
                req_items.append(req.text)
            requirements = "\n".join(req_items)
        
        input_data = ""
        if root.find('input_data') is not None:
            input_items = []
            for item in root.find('input_data').findall('item'):
                input_items.append(item.text)
            input_data = "\n".join(input_items)
        
        result = root.find('result').text if root.find('result') is not None else ""
        
        print(f"DEBUG: Данные из XML - Title: {title}, Student: {student}")
        
        # Пробуем загрузить в Yandex Object Storage
        cloud_url = None
        try:
            # Импортируем здесь, чтобы не падать если библиотеки нет
            import boto3
            from botocore.client import Config
            import os
            
            # Получаем переменные окружения
            access_key = os.getenv('YC_ACCESS_KEY_ID')
            secret_key = os.getenv('YC_SECRET_ACCESS_KEY')
            bucket_name = os.getenv('YC_BUCKET_NAME', 'forum-xml-files')
            
            print(f"DEBUG: YC_ACCESS_KEY_ID: {'Установлен' if access_key else 'НЕТ'}")
            print(f"DEBUG: YC_BUCKET_NAME: {bucket_name}")
            
            if not access_key or not secret_key:
                print("DEBUG: Не настроены переменные окружения Yandex Cloud, пропускаем загрузку в Object Storage")
            else:
                # Создаем клиент
                s3_client = boto3.client(
                    's3',
                    endpoint_url='https://storage.yandexcloud.net',
                    aws_access_key_id=access_key,
                    aws_secret_access_key=secret_key,
                    config=Config(signature_version='s3v4')
                )
                
                # Загружаем файл
                s3_client.put_object(
                    Bucket=bucket_name,
                    Key=unique_filename,
                    Body=content,
                    ContentType='application/xml'
                )
                
                # Формируем URL
                cloud_url = f"https://storage.yandexcloud.net/{bucket_name}/{unique_filename}"
                print(f"DEBUG: Файл загружен в Object Storage: {cloud_url}")
                
        except Exception as s3_error:
            print(f"DEBUG: Ошибка при загрузке в Object Storage: {str(s3_error)}")
            # Если не удалось загрузить в Object Storage, сохраняем только локально
            cloud_url = None
        
        # Создаем запись в базе данных
        xml_assignment = models.XMLAssignment(
            filename=unique_filename,  # Теперь переменная определена!
            original_name=xml_file.filename,
            cloud_url=cloud_url,
            file_size=len(content),
            user_id=user.id,
            title=title,
            description=description,
            student=student,
            subject=subject,
            requirements=requirements,
            input_data=input_data,
            result=result
        )
        
        db.add(xml_assignment)
        db.commit()
        db.refresh(xml_assignment)

        # Делаем все старые файлы пользователя неактивными
        db.query(models.XMLAssignment).filter(
            models.XMLAssignment.user_id == user.id,
            models.XMLAssignment.id != xml_assignment.id
        ).update({"is_active": False})

        # Новый файл делаем активным
        xml_assignment.is_active = True

        # Обновляем основное задание
        assignment = db.query(models.LabWork).first()
        if not assignment:
            assignment = models.LabWork()
            db.add(assignment)
        
        assignment.title = title
        assignment.description = description
        assignment.student_name = student
        assignment.subject = subject
        assignment.requirements = requirements
        assignment.input_data = input_data
        assignment.result = result
        assignment.xml_file_url = cloud_url
        
        db.commit()
        
        # Удаляем временный файл
        import os
        if os.path.exists(local_filename):
            os.remove(local_filename)
        
        print(f"DEBUG: Загрузка завершена успешно, ID: {xml_assignment.id}")
        
        return RedirectResponse(
            url=f"/edit-assignment?message=Файл {xml_file.filename} успешно загружен", 
            status_code=status.HTTP_303_SEE_OTHER
        )
        
    except Exception as e:
        print(f"DEBUG: Общая ошибка при загрузке: {str(e)}")
        import traceback
        traceback.print_exc()
        
        # Получаем список файлов пользователя для отображения
        user_files = db.query(models.XMLAssignment).filter(
            models.XMLAssignment.user_id == user.id
        ).all() if user else []
        
        return templates.TemplateResponse("edit_assignment.html", {
            "request": request,
            "assignment": db.query(models.LabWork).first(),
            "user": user,
            "xml_files": user_files,
            "error": f"Ошибка при обработке файла: {str(e)}"
        })


@app.post("/edit-xml/{xml_id}")
async def edit_xml_assignment(
    request: Request,
    xml_id: int,
    title: str = Form(...),
    description: str = Form(...),
    student: str = Form(...),
    subject: str = Form(...),
    requirements: str = Form(...),
    input_data: str = Form(...),
    result: str = Form(...),
    db: Session = Depends(get_db)
):
    """Редактирование XML задания в базе данных"""
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    
    # Очищаем текст от лишних пробелов
    title = title.strip()
    description = description.strip()
    student = student.strip()
    subject = subject.strip()
    requirements = requirements.strip()
    input_data = input_data.strip()
    result = result.strip()
    
    print(f"DEBUG: Редактирование XML с ID: {xml_id}")
    print(f"DEBUG: Новые данные - Title: {title}, Student: {student}")
    
    # Находим запись для редактирования
    xml_assignment = db.query(models.XMLAssignment).filter(
        models.XMLAssignment.id == xml_id,
        models.XMLAssignment.user_id == user.id  # Проверяем владельца
    ).first()
    
    if not xml_assignment:
        raise HTTPException(status_code=404, detail="Файл не найден")
    
    # Обновляем поля
    xml_assignment.title = title
    xml_assignment.description = description
    xml_assignment.student = student
    xml_assignment.subject = subject
    xml_assignment.requirements = requirements
    xml_assignment.input_data = input_data
    xml_assignment.result = result
    
    # Обновляем дату изменения
    xml_assignment.upload_date = datetime.now()
    
    try:
        db.commit()
        db.refresh(xml_assignment)
        print(f"DEBUG: XML файл {xml_id} успешно обновлен")
        
        return RedirectResponse(
            url=f"/edit-assignment?message=Файл '{title}' успешно обновлен",
            status_code=status.HTTP_303_SEE_OTHER
        )
        
    except Exception as e:
        db.rollback()
        print(f"DEBUG: Ошибка при обновлении XML: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка при обновлении файла: {str(e)}"
        )


@app.post("/delete-xml/{xml_id}")
async def delete_xml_assignment(
    request: Request,
    xml_id: int,
    db: Session = Depends(get_db)
):
    """Удаление XML файла из базы данных и облачного хранилища"""
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    
    print(f"DEBUG: Удаление XML с ID: {xml_id}")
    
    # Находим запись
    xml_assignment = db.query(models.XMLAssignment).filter(
        models.XMLAssignment.id == xml_id,
        models.XMLAssignment.user_id == user.id
    ).first()
    
    if not xml_assignment:
        raise HTTPException(status_code=404, detail="Файл не найден")
    
    # Сохраняем название для сообщения
    file_title = xml_assignment.title or xml_assignment.original_name
    
    try:
        # Если есть cloud_url, удаляем из Object Storage
        if xml_assignment.cloud_url:
            try:
                import boto3
                from botocore.client import Config
                import os
                
                # Получаем имя файла из URL
                bucket_name = os.getenv('YC_BUCKET_NAME', 'forum-xml-files')
                file_key = xml_assignment.cloud_url.split(f"https://storage.yandexcloud.net/{bucket_name}/")[-1]
                
                # Создаем клиент S3
                s3_client = boto3.client(
                    's3',
                    endpoint_url='https://storage.yandexcloud.net',
                    aws_access_key_id=os.getenv('YC_ACCESS_KEY_ID'),
                    aws_secret_access_key=os.getenv('YC_SECRET_ACCESS_KEY'),
                    config=Config(signature_version='s3v4')
                )
                
                # Удаляем файл из Object Storage
                s3_client.delete_object(
                    Bucket=bucket_name,
                    Key=file_key
                )
                print(f"DEBUG: Файл удален из Object Storage: {file_key}")
                
            except Exception as s3_error:
                print(f"DEBUG: Ошибка при удалении из Object Storage: {str(s3_error)}")
                # Продолжаем удаление из БД даже если ошибка в облаке
        
        # Удаляем запись из базы данных
        db.delete(xml_assignment)
        db.commit()
        
        print(f"DEBUG: XML файл {xml_id} успешно удален")
        
        return RedirectResponse(
            url=f"/edit-assignment?message=Файл '{file_title}' успешно удален",
            status_code=status.HTTP_303_SEE_OTHER
        )
        
    except Exception as e:
        db.rollback()
        print(f"DEBUG: Ошибка при удалении XML: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка при удалении файла: {str(e)}"
        )


@app.post("/set-active-xml/{xml_id}")
async def set_active_xml(
    xml_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """Устанавливает XML файл как активный для текущего пользователя"""
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    
    # Находим файл пользователя
    xml_file = db.query(models.XMLAssignment).filter(
        models.XMLAssignment.id == xml_id,
        models.XMLAssignment.user_id == user.id
    ).first()
    
    if not xml_file:
        raise HTTPException(status_code=404, detail="Файл не найден")
    
    # Сбрасываем флаги активных файлов у пользователя
    db.query(models.XMLAssignment).filter(
        models.XMLAssignment.user_id == user.id
    ).update({"is_active": False})
    
    # Устанавливаем текущий файл как активный
    xml_file.is_active = True
    db.commit()
    
    return RedirectResponse(
        url="/edit-assignment?message=Файл установлен как активный",
        status_code=status.HTTP_303_SEE_OTHER
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
