# AIRTIME ANALYZER

Измерение времени полёта и расчётной высоты вертикального прыжка по видео или с камеры.

## Запуск

Нужен Python 3.10–3.14. Node.js не нужен: интерфейс уже собран в `frontend/dist`.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py   