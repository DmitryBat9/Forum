import boto3
from botocore.client import Config
import os
from dotenv import load_dotenv
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime

load_dotenv()

class YandexStorage:
    def __init__(self):
        self.s3 = boto3.client(
            's3',
            endpoint_url='https://storage.yandexcloud.net',
            aws_access_key_id=os.getenv('YC_ACCESS_KEY_ID'),
            aws_secret_access_key=os.getenv('YC_SECRET_ACCESS_KEY'),
            config=Config(signature_version='s3v4')
        )
        self.bucket = os.getenv('YC_BUCKET_NAME', 'forum-xml-files')
    
    def upload_xml(self, file_content, filename=None):
        """Загружает XML файл в Object Storage"""
        if not filename:
            filename = f"assignment_{uuid.uuid4()}.xml"
        
        self.s3.put_object(
            Bucket=self.bucket,
            Key=filename,
            Body=file_content,
            ContentType='application/xml',
            Metadata={
                'uploaded_at': datetime.now().isoformat(),
                'original_name': filename
            }
        )
        
        # Генерируем публичную ссылку (если бакет публичный)
        return {
            'filename': filename,
            'url': f"https://storage.yandexcloud.net/{self.bucket}/{filename}",
            'size': len(file_content)
        }
    
    def download_xml(self, filename):
        """Скачивает XML файл из Object Storage"""
        response = self.s3.get_object(Bucket=self.bucket, Key=filename)
        return response['Body'].read()
    
    def parse_xml_content(self, xml_content):
        """Парсит XML и извлекает данные задания"""
        try:
            root = ET.fromstring(xml_content)
            
            # Предполагаемая структура XML из вашего примера
            data = {
                'title': root.find('title').text if root.find('title') is not None else '',
                'description': root.find('description').text if root.find('description') is not None else '',
                'student': root.find('student').text if root.find('student') is not None else '',
                'subject': root.find('subject').text if root.find('subject') is not None else '',
                'requirements': [req.text for req in root.findall('.//requirement')],
                'input_data': [data.text for data in root.findall('.//input_data')],
                'result': root.find('result').text if root.find('result') is not None else ''
            }
            return data
        except Exception as e:
            print(f"Ошибка парсинга XML: {e}")
            return None
    
    def list_xml_files(self):
        """Список всех XML файлов в бакете"""
        try:
            response = self.s3.list_objects_v2(Bucket=self.bucket)
            files = []
            if 'Contents' in response:
                for obj in response['Contents']:
                    if obj['Key'].endswith('.xml'):
                        files.append({
                            'name': obj['Key'],
                            'size': obj['Size'],
                            'last_modified': obj['LastModified'].isoformat(),
                            'url': f"https://storage.yandexcloud.net/{self.bucket}/{obj['Key']}"
                        })
            return files
        except Exception as e:
            print(f"Ошибка получения списка файлов: {e}")
            return []

storage = YandexStorage()
