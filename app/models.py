from sqlalchemy import Boolean, Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base
from datetime import datetime

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    topics = relationship("Topic", back_populates="author")
    posts = relationship("Post", back_populates="author")
    assignments = relationship("XMLAssignment", back_populates="uploaded_by")

class Topic(Base):
    __tablename__ = "topics"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True, nullable=False)
    description = Column(Text)
    is_public = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    author_id = Column(Integer, ForeignKey("users.id"))

    author = relationship("User", back_populates="topics")
    posts = relationship("Post", back_populates="topic")

class Post(Base):
    __tablename__ = "posts"
    id = Column(Integer, primary_key=True, index=True)
    content = Column(Text, nullable=False)
    is_public = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    author_id = Column(Integer, ForeignKey("users.id"))
    topic_id = Column(Integer, ForeignKey("topics.id"))

    author = relationship("User", back_populates="posts")
    topic = relationship("Topic", back_populates="posts")

class LabWork(Base):
    __tablename__ = "lab_work"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text)
    student_name = Column(String, nullable=False)
    subject = Column(String)
    requirements = Column(Text)
    input_data = Column(Text)
    result = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    xml_file_url = Column(String)  # Ссылка на XML в облачном хранилище
    
    @classmethod
    def get_default_assignment(cls):
        """Возвращает стартовый шаблон задания"""
        return {
            "title": "Учебный форум - Лабораторная работа",
            "description": """
                Добро пожаловать на учебный форум! 
                Этот проект реализует веб-форум с облачной интеграцией XML заданий.
                
                Возможности:
                • Создание тем и сообщений
                • Регистрация и авторизация пользователей
                • Загрузка XML заданий в Yandex Cloud
                • Редактирование и управление заданиями
                • Хранение данных в SQLite и облачном хранилище
            """,
            "student_name": "Пример студента",
            "subject": "Виртуализация и облачные хранилища",
            "requirements": "Изучите возможности форума и загрузите свое XML задание",
            "input_data": "Инструкция по использованию доступна в разделе 'Загрузить XML'",
            "result": "Полнофункциональный учебный форум с облачной интеграцией"
        }

class XMLAssignment(Base):
    __tablename__ = "xml_assignments"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, unique=True, index=True)
    cloud_url = Column(String)
    original_name = Column(String)
    file_size = Column(Integer)
    upload_date = Column(DateTime, default=datetime.utcnow)
    user_id = Column(Integer, ForeignKey("users.id"))
    is_active = Column(Boolean, default=False)
    # Поля из XML
    title = Column(String)
    description = Column(Text)
    student = Column(String)
    subject = Column(String)
    requirements = Column(Text)
    input_data = Column(Text)
    result = Column(Text)

    # Исправьте на "uploaded_by" если нужно:
    uploaded_by = relationship("User", back_populates="assignments")
