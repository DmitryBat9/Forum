from fastapi import FastAPI, Request, Depends, Form, HTTPException, status, Response
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload
import secrets
from datetime import datetime, timedelta
import os

from app.database import get_db, engine
from app import models

from fastapi import UploadFile, File
import shutil
import uuid
import xml.etree.ElementTree as ET
import os

# Создаем таблицы в БД
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Учебный форум",
    version="1.0.0"
)

# Подключаем статические файлы и шаблоны
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# Простая система аутентификации (в памяти)
active_sessions = {}


def get_current_user(request: Request):
    user_id = request.cookies.get("user_id")
    return active_sessions.get(user_id)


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

    # Получаем задание лабораторной работы (первую запись, если есть)
    assignment = db.query(models.LabWork).first()

    return templates.TemplateResponse("index.html", {
        "request": request,
        "user": user,
        "topics": topics,
        "posts": posts,
        "assignment": assignment  # Добавляем assignment в контекст
    })


@app.get("/health")
async def health_check():
    return {"status": "healthy", "message": "Форум работает!", "database": "SQLite"}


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
async def edit_assignment_page(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login")

    assignment = db.query(models.LabWork).first()
    return templates.TemplateResponse("edit_assignment.html", {
        "request": request,
        "assignment": assignment,
        "user": user
    })


@app.post("/update-assignment")
async def update_assignment(
        request: Request,
        title: str = Form(...),
        description: str = Form(...),
        student_name: str = Form(...),
        subject: str = Form(...),
        requirements: str = Form(...),
        input_data: str = Form(...),
        result: str = Form(...),
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    assignment = db.query(models.LabWork).first()
    if not assignment:
        assignment = models.LabWork()
        db.add(assignment)

    assignment.title = title
    assignment.description = description
    assignment.student_name = student_name
    assignment.subject = subject
    assignment.requirements = requirements
    assignment.input_data = input_data
    assignment.result = result

    db.commit()

    return RedirectResponse(url="/edit-assignment?message=Задание успешно обновлено",
                            status_code=status.HTTP_303_SEE_OTHER)


@app.post("/upload-xml")
async def upload_xml(
        request: Request,
        xml_file: UploadFile = File(...),
        db: Session = Depends(get_db)
):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    # Проверяем что файл XML
    if not xml_file.filename.endswith('.xml'):
        return templates.TemplateResponse("edit_assignment.html", {
            "request": request,
            "assignment": db.query(models.LabWork).first(),
            "user": user,
            "error": "Файл должен быть в формате XML"
        })

    # Сохраняем файл временно
    file_location = f"temp_{uuid.uuid4()}_{xml_file.filename}"
    with open(file_location, "wb") as buffer:
        content = await xml_file.read()
        buffer.write(content)

    try:
        # Парсим XML
        tree = ET.parse(file_location)
        root = tree.getroot()

        assignment = db.query(models.LabWork).first()
        if not assignment:
            assignment = models.LabWork()
            db.add(assignment)

        # Обновляем данные из XML
        assignment.title = root.find('title').text if root.find('title') is not None else assignment.title
        assignment.description = root.find('description').text if root.find(
            'description') is not None else assignment.description
        assignment.student_name = root.find('student_name').text if root.find(
            'student_name') is not None else assignment.student_name
        assignment.subject = root.find('subject').text if root.find('subject') is not None else assignment.subject
        assignment.requirements = root.find('requirements').text if root.find(
            'requirements') is not None else assignment.requirements
        assignment.input_data = root.find('input_data').text if root.find(
            'input_data') is not None else assignment.input_data
        assignment.result = root.find('result').text if root.find('result') is not None else assignment.result

        db.commit()

        # Удаляем временный файл
        os.remove(file_location)

        return RedirectResponse(url="/edit-assignment?message=XML успешно загружен и данные обновлены",
                                status_code=status.HTTP_303_SEE_OTHER)

    except Exception as e:
        # Удаляем временный файл в случае ошибки
        if os.path.exists(file_location):
            os.remove(file_location)
        return templates.TemplateResponse("edit_assignment.html", {
            "request": request,
            "assignment": db.query(models.LabWork).first(),
            "user": user,
            "error": f"Ошибка при обработке XML: {str(e)}"
        })


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)