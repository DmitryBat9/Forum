from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session
from app.database import get_db
from app.cloud_storage import storage
from app import models
import uuid
from datetime import datetime
import json

router = APIRouter(prefix="/api/xml", tags=["XML Assignments"])

@router.post("/upload")
async def upload_xml_assignment(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """Загружает XML файл в Object Storage и сохраняет метаданные в БД"""
    
    # Проверяем, что файл XML
    if not file.filename.endswith('.xml'):
        raise HTTPException(status_code=400, detail="Только XML файлы разрешены")
    
    try:
        # Читаем содержимое файла
        content = await file.read()
        
        # Загружаем в Object Storage
        upload_result = storage.upload_xml(content, file.filename)
        
        # Парсим XML
        parsed_data = storage.parse_xml_content(content)
        
        if not parsed_data:
            raise HTTPException(status_code=400, detail="Некорректный XML формат")
        
        # Сохраняем в базу данных
        db_assignment = models.XMLAssignment(
            filename=upload_result['filename'],
            cloud_url=upload_result['url'],
            original_name=file.filename,
            file_size=upload_result['size'],
            upload_date=datetime.utcnow(),
            title=parsed_data.get('title', ''),
            description=parsed_data.get('description', ''),
            student=parsed_data.get('student', ''),
            subject=parsed_data.get('subject', ''),
            requirements=json.dumps(parsed_data.get('requirements', []), ensure_ascii=False),
            input_data=json.dumps(parsed_data.get('input_data', []), ensure_ascii=False),
            result=parsed_data.get('result', ''),
            user_id=1  # Временно, позже замените на текущего пользователя
        )
        
        db.add(db_assignment)
        db.commit()
        db.refresh(db_assignment)
        
        return {
            "message": "XML файл успешно загружен",
            "filename": upload_result['filename'],
            "url": upload_result['url'],
            "parsed_data": parsed_data
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка загрузки: {str(e)}")

@router.get("/list")
async def list_xml_assignments(db: Session = Depends(get_db)):
    """Возвращает список всех загруженных XML заданий"""
    assignments = db.query(models.XMLAssignment).all()
    
    # Также получаем список файлов напрямую из Object Storage для проверки
    cloud_files = storage.list_xml_files()
    
    return {
        "database_entries": [
            {
                "id": a.id,
                "filename": a.filename,
                "title": a.title,
                "upload_date": a.upload_date.isoformat(),
                "cloud_url": a.cloud_url
            } for a in assignments
        ],
        "cloud_files": cloud_files
    }

@router.get("/download/{filename}")
async def download_xml_assignment(filename: str):
    """Скачивает XML файл из Object Storage"""
    try:
        content = storage.download_xml(filename)
        return {
            "filename": filename,
            "content": content.decode('utf-8')
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Файл не найден: {str(e)}")

@router.get("/{assignment_id}")
async def get_assignment_details(assignment_id: int, db: Session = Depends(get_db)):
    """Возвращает детальную информацию о задании"""
    assignment = db.query(models.XMLAssignment).filter(models.XMLAssignment.id == assignment_id).first()
    
    if not assignment:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    
    # Загружаем актуальное содержимое из Object Storage
    try:
        xml_content = storage.download_xml(assignment.filename)
        parsed_data = storage.parse_xml_content(xml_content)
    except:
        parsed_data = None
    
    return {
        "assignment": {
            "id": assignment.id,
            "title": assignment.title,
            "description": assignment.description,
            "student": assignment.student,
            "subject": assignment.subject,
            "requirements": json.loads(assignment.requirements) if assignment.requirements else [],
            "input_data": json.loads(assignment.input_data) if assignment.input_data else [],
            "result": assignment.result,
            "upload_date": assignment.upload_date.isoformat(),
            "cloud_url": assignment.cloud_url
        },
        "current_xml_content": parsed_data
    }
