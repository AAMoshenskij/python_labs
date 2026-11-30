# python_labs

Лабораторные работы по Python. Каждая работа — отдельный проект в своей папке
со своими `pyproject.toml`, `README.md`, `REPORT.md` и `AI_USAGE.md`.

| Работа | Папка | Теги | Описание |
|---|---|---|---|
| ЛР 1 | [lab1](lab1/) | `lab-1-stage-a`, `lab-1` | Приём работ и расширяемые анализаторы (Python Core) |
| ЛР 2 | [lab2](lab2/) | `lab-2-stage-a`, `lab-2` | Анализ сходства и оценка качества (Python Core) |

Промежуточный коммит работы N отмечается тегом `lab-N-stage-a`, итоговый — `lab-N`.

Запуск работы — по инструкции в её `README.md`, из папки работы. ЛР 2 продолжает пакет
`school-intake` из ЛР 1 под тем же именем, поэтому у каждой работы своё виртуальное окружение:

```powershell
cd lab2
py -3 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest
```
