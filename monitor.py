import requests
import json
import time
from datetime import datetime
import os
import socket
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Конфигурация
TELEGRAM_BOT_TOKEN = "7575735461:AAHk-iom-olgz6DarQAWFN3mMY8Ru5vxW1A"
TELEGRAM_CHAT_ID = "962947046"
FREELANCEHUNT_TOKEN = "5121738c07654e05f5d2d0b2d15c9c129d739818"
FREELANCEHUNT_API_URL = "https://api.freelancehunt.com/v2/projects"
FREELANCEHUNT_THREADS_URL = "https://api.freelancehunt.com/v2/threads"
SENT_IDS_FILE = "sent_ids.json"
LAST_MESSAGE_FILE = "last_message.json"
CHECK_INTERVAL = 60  # секунды

# LLM API для умной фильтрации
LLM_API_URL = "http://localhost:20128/v1/chat/completions"
LLM_API_KEY = "sk-296c2f7a757a51d2-jsnjw6-58b69433"
LLM_MODEL = "kr/claude-haiku-4.5"

# Ключевые слова для фильтрации (fallback если LLM не работает)
KEYWORDS = [
    "парсинг", "parsing",
    "крипто", "crypto",
    "база данных", "sqlite", "postgresql",
    "aiogram",
    "devops",
    "linux",
    "сервер", "server"
]

# Настройка сессии с повторными попытками
def create_session():
    """Создание сессии с автоматическими повторами"""
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    
    # Установка DNS резолвера
    original_getaddrinfo = socket.getaddrinfo
    def custom_getaddrinfo(*args):
        try:
            return original_getaddrinfo(*args)
        except socket.gaierror:
            # Fallback на Google DNS
            log("DNS ошибка, пробую альтернативный резолвер...")
            return original_getaddrinfo(*args)
    socket.getaddrinfo = custom_getaddrinfo
    
    return session

# Глобальная сессия
SESSION = create_session()


def log(message):
    """Логирование с временной меткой"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def load_sent_ids():
    """Загрузка отправленных ID из файла"""
    if os.path.exists(SENT_IDS_FILE):
        try:
            with open(SENT_IDS_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception as e:
            log(f"Ошибка загрузки sent_ids.json: {e}")
            return set()
    return set()


def save_sent_ids(sent_ids):
    """Сохранение отправленных ID в файл"""
    try:
        with open(SENT_IDS_FILE, "w", encoding="utf-8") as f:
            json.dump(list(sent_ids), f, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"Ошибка сохранения sent_ids.json: {e}")


def load_last_message_id():
    """Загрузка ID последнего сообщения"""
    if os.path.exists(LAST_MESSAGE_FILE):
        try:
            with open(LAST_MESSAGE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("last_message_id", 0)
        except Exception as e:
            log(f"Ошибка загрузки last_message.json: {e}")
            return 0
    return 0


def save_last_message_id(message_id):
    """Сохранение ID последнего сообщения"""
    try:
        with open(LAST_MESSAGE_FILE, "w", encoding="utf-8") as f:
            json.dump({"last_message_id": message_id}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"Ошибка сохранения last_message.json: {e}")


def get_projects():
    """Получение списка проектов с Freelancehunt API"""
    headers = {
        "Authorization": f"Bearer {FREELANCEHUNT_TOKEN}",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    try:
        # Используем глобальную сессию с retry
        response = SESSION.get(FREELANCEHUNT_API_URL, headers=headers, timeout=30, verify=True)
        response.raise_for_status()
        log(f"✓ API проектов ответил успешно (статус {response.status_code})")
        return response.json()
    except requests.exceptions.ConnectionError as e:
        log(f"Ошибка соединения: {e}")
        return None
    except requests.exceptions.Timeout:
        log(f"Таймаут при подключении к API")
        return None
    except requests.exceptions.HTTPError as e:
        log(f"HTTP ошибка: {e}")
        return None
    except Exception as e:
        log(f"Неизвестная ошибка: {e}")
        return None


def get_threads():
    """Получение списка тредов (переписок) с Freelancehunt API"""
    headers = {
        "Authorization": f"Bearer {FREELANCEHUNT_TOKEN}",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    try:
        response = SESSION.get(FREELANCEHUNT_THREADS_URL, headers=headers, timeout=30, verify=True)
        response.raise_for_status()
        log(f"✓ API тредов ответил успешно (статус {response.status_code})")
        return response.json()
    except requests.exceptions.ConnectionError as e:
        log(f"Ошибка соединения к threads API: {e}")
        return None
    except requests.exceptions.Timeout:
        log(f"Таймаут при подключении к threads API")
        return None
    except requests.exceptions.HTTPError as e:
        log(f"HTTP ошибка threads API: {e}")
        return None
    except Exception as e:
        log(f"Неизвестная ошибка threads API: {e}")
        return None


def check_keywords(text):
    """Проверка наличия ключевых слов в тексте (fallback)"""
    if not text:
        return False
    text_lower = text.lower()
    return any(keyword.lower() in text_lower for keyword in KEYWORDS)


def is_good_project(title, description):
    """Умная фильтрация проектов через LLM"""
    try:
        response = requests.post(
            LLM_API_URL,
            headers={
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": LLM_MODEL,
                "messages": [{
                    "role": "user",
                    "content": f"""Ты помощник фрилансера. Оцени проект по двум критериям:

1. Подходит ли для разработчика: Telegram боты, парсеры, автоматизация, Python, DevOps, серверы, VPS, скрипты, базы данных

2. Можно ли выполнить быстро с помощью AI (Claude/GPT) — например написать код, скрипт, бота, автоматизацию

Название: {title}
Описание: {description}

Формат ответа:
YES: краткая причина (1 предложение)
или
NO"""
                }],
                "max_tokens": 100
            },
            timeout=10
        )
        result = response.json()
        answer = result['choices'][0]['message']['content'].strip()
        
        if "YES" in answer.upper():
            # Извлекаем причину после "YES:"
            reason = answer.split("YES:", 1)[-1].strip() if "YES:" in answer else "Подходит по критериям"
            log(f"  🤖 LLM: YES - {reason}")
            return True, reason
        else:
            log(f"  🤖 LLM: NO - не подходит")
            return False, None
            
    except Exception as e:
        log(f"  ⚠️ Ошибка LLM API: {e}, использую keyword фильтр")
        # Fallback на keyword фильтрацию
        if check_keywords(title) or check_keywords(description):
            return True, "Найдены ключевые слова"
        return False, None


def send_telegram_message(text):
    """Отправка сообщения в Telegram"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    
    try:
        response = SESSION.post(url, json=payload, timeout=10)
        response.raise_for_status()
        return True
    except Exception as e:
        log(f"Ошибка отправки в Telegram: {e}")
        return False


def check_new_messages():
    """Проверка новых сообщений в тредах"""
    try:
        last_message_id = load_last_message_id()
        data = get_threads()
        
        if not data or "data" not in data:
            return
        
        threads = data["data"]
        new_messages = []
        max_message_id = last_message_id
        
        for thread in threads:
            thread_id = thread.get("id")
            attributes = thread.get("attributes", {})
            
            # Получаем последнее сообщение в треде
            last_message = attributes.get("last_message")
            if not last_message:
                continue
            
            message_id = last_message.get("id", 0)
            
            # Если это новое сообщение
            if message_id > last_message_id:
                # Проверяем, что сообщение не от меня
                from_user = last_message.get("from")
                if from_user and from_user.get("type") == "employer":
                    new_messages.append({
                        "thread_id": thread_id,
                        "message_id": message_id,
                        "from_name": f"{from_user.get('first_name', '')} {from_user.get('last_name', '')}".strip(),
                        "message_text": last_message.get("message", ""),
                        "project_name": attributes.get("subject", "Без названия"),
                        "thread_url": thread.get("links", {}).get("self", {}).get("web", "")
                    })
                    
                    if message_id > max_message_id:
                        max_message_id = message_id
        
        # Отправляем уведомления о новых сообщениях
        if new_messages:
            log(f"📬 Найдено {len(new_messages)} новых сообщений!")
            for msg in new_messages:
                notification = f"""💬 <b>НОВОЕ СООБЩЕНИЕ!</b>

👤 От: {msg['from_name']}
📌 Проект: {msg['project_name']}
💬 Сообщение: {msg['message_text'][:200]}{'...' if len(msg['message_text']) > 200 else ''}

🔗 <a href="{msg['thread_url']}">Открыть переписку</a>"""
                
                if send_telegram_message(notification):
                    log(f"✓ Уведомление о сообщении {msg['message_id']} отправлено")
                    time.sleep(1)
            
            # Сохраняем ID последнего сообщения
            save_last_message_id(max_message_id)
        else:
            log("📭 Новых сообщений нет")
            
    except Exception as e:
        log(f"Ошибка при проверке сообщений: {e}")


def format_notification(project, reason=None):
    """Форматирование уведомления о проекте"""
    try:
        # Извлечение данных
        project_id = project.get("id")
        attributes = project.get("attributes", {})
        name = attributes.get("name", "Без названия")
        
        # Бюджет (может быть null)
        budget = attributes.get("budget")
        if budget and isinstance(budget, dict):
            budget_amount = budget.get("amount", "Не указан")
            budget_currency = budget.get("currency", "UAH")
            budget_text = f"{budget_amount} {budget_currency}"
        else:
            budget_text = "Не указан"
        
        # Время публикации
        published_at = attributes.get("published_at")
        time_ago = "недавно"
        if published_at:
            try:
                pub_time = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
                now = datetime.now(pub_time.tzinfo)
                diff_minutes = int((now - pub_time).total_seconds() / 60)
                if diff_minutes < 60:
                    time_ago = f"{diff_minutes} минут назад"
                elif diff_minutes < 1440:
                    time_ago = f"{diff_minutes // 60} часов назад"
                else:
                    time_ago = f"{diff_minutes // 1440} дней назад"
            except:
                pass
        
        # Количество ставок
        bids_count = attributes.get("bid_count", 0)
        
        # Ссылка на проект из API
        links = project.get("links", {})
        self_link = links.get("self", {})
        project_url = self_link.get("web", f"https://freelancehunt.com/project/{project_id}")
        
        # Формирование сообщения
        message = f"""🆕 <b>НОВЫЙ ПРОЕКТ!</b>

📌 <b>{name}</b>
💰 Бюджет: {budget_text}
⏰ Опубликован: {time_ago}
👥 Ставок: {bids_count}"""
        
        # Добавляем причину от AI
        if reason:
            message += f"\n\n💡 <b>Почему подходит:</b> {reason}"
        
        message += f"\n\n🔗 <a href=\"{project_url}\">Перейти к проекту</a>"
        
        return message
    except Exception as e:
        log(f"Ошибка форматирования уведомления: {e}")
        return None


def monitor_projects():
    """Основной цикл мониторинга"""
    log("Запуск мониторинга Freelancehunt...")
    sent_ids = load_sent_ids()
    log(f"Загружено {len(sent_ids)} отправленных проектов")
    
    while True:
        try:
            # Проверка новых проектов
            log("Проверка новых проектов...")
            data = get_projects()
            
            if data and "data" in data:
                projects = data["data"]
                new_count = 0
                
                for project in projects:
                    project_id = project.get("id")
                    
                    # Пропускаем уже отправленные или проверенные
                    if project_id in sent_ids:
                        continue
                    
                    # Получаем данные проекта
                    attributes = project.get("attributes", {})
                    name = attributes.get("name", "")
                    description = attributes.get("description", "")
                    
                    log(f"🔍 Проверяю проект {project_id}: {name[:60]}...")
                    
                    # Используем LLM для умной фильтрации
                    is_good, reason = is_good_project(name, description)
                    
                    if is_good:
                        log(f"✓ Проект подходит! Отправляю уведомление...")
                        
                        # Форматирование и отправка с причиной
                        message = format_notification(project, reason)
                        if message and send_telegram_message(message):
                            sent_ids.add(project_id)
                            save_sent_ids(sent_ids)
                            new_count += 1
                            log(f"✓ Уведомление отправлено для проекта {project_id}")
                            time.sleep(1)  # Задержка между отправками
                    else:
                        log(f"✗ Проект не подходит, пропускаю")
                        # Добавляем в sent_ids чтобы больше не проверять
                        sent_ids.add(project_id)
                        save_sent_ids(sent_ids)
                
                if new_count > 0:
                    log(f"Отправлено {new_count} новых уведомлений")
                else:
                    log("Новых проектов не найдено")
            else:
                log("Не удалось получить данные проектов")
            
            # Проверка новых сообщений
            log("Проверка новых сообщений...")
            check_new_messages()
        
        except Exception as e:
            log(f"Ошибка в цикле мониторинга: {e}")
        
        # Ожидание перед следующей проверкой
        log(f"Ожидание {CHECK_INTERVAL} секунд...")
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    monitor_projects()
