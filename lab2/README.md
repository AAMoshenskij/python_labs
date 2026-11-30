# school-intake — ЛР 2: анализ сходства и оценка качества

Траектория **Python Core**, уровень: основной + углубление Core (property-based тесты симметрии и
диапазона score, сохранение evidence при AST-нормализации). Проект продолжает ЛР 1: модули приёма
(`models`, `validation`, `sources`, анализаторы) перенесены и дополнены пакетами `similarity` и
`evaluation`. Зависимостей времени выполнения нет, только стандартная библиотека. Нужен **Python 3.12+**.

Отчёт — [REPORT.md](REPORT.md), использование ИИ — [AI_USAGE.md](AI_USAGE.md),
результаты эксперимента — [reports/experiment.md](reports/experiment.md).

## Установка

Все команды выполняются из папки `lab2/`. Пакет называется так же, как в ЛР 1 (`school-intake`),
поэтому для ЛР 2 нужно своё виртуальное окружение (Windows PowerShell):

```powershell
cd lab2
py -3 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # только если PowerShell блокирует activate
.venv\Scripts\activate
pip install -e ".[dev]"        # pytest, ruff, mypy, hypothesis
```

## Запуск

```powershell
# этап А: все пары сдач одного задания с основаниями (версии одного студента — отдельным списком)
school-intake similarity data\corpus\submissions.jsonl --assignments data\corpus\assignments.json --method token
school-intake similarity data\corpus\submissions.jsonl --assignments data\corpus\assignments.json --method ast --output pairs.jsonl

# top-k кандидатов для сдачи (без самой работы и сдач других заданий)
school-intake topk data\corpus\submissions.jsonl --assignments data\corpus\assignments.json --submission sub-027 -k 3 --method ast

# этап Б: сравнение методов на учебном корпусе, версионированный отчёт
school-intake evaluate --output reports\experiment.json --markdown reports\experiment.md

# сценарий защиты, замеры, профиль, пересборка корпуса
python scripts\defense_demo.py
python scripts\benchmark.py --label after
python scripts\profile_similarity.py --label after --method token
python scripts\build_corpus.py
```

Параметры `similarity` и `topk`: `--method token|ast`, `--threshold` (по умолчанию — порог, выбранный
на наборе настройки: token 0.27, ast 0.59), `--ngram 3`, `--on-syntax-error error|token_fallback`,
`--keep-template` (не исключать шаблон из score), `--min-score` (для `similarity`: выводить пары с
score не ниже; пары с `score=null` выводятся всегда).

Коды завершения: `0` — успех; `1` — ошибки отдельных записей или неизвестная сдача; `2` — источник,
задания или корпус недоступны. JSON — в stdout, диагностика — в stderr.

## Проверки

```powershell
pytest
mypy
ruff check .
```

## Структура

```
src/school_intake/
  similarity/
    config.py     SimilarityConfig: метод, n, исключение шаблона, политика SyntaxError, порог; config_hash
    tokens.py     token baseline через tokenize; строки шаблона (TemplateSignatures)
    ast_repr.py   AST: прямой обход в порядке исходника, нормализация имён _0, _1, … по первому появлению
    features.py   FeatureSet: n-граммы, диапазоны строк, флаги шаблона; статусы ok / empty / invalid_code
    pipeline.py   ленивый конвейер read -> validate -> features, журнал ошибок записей
    index.py      FeatureIndex: признаки по заданиям, статистика числа пар
    compare.py    Jaccard, compare_pair (score, evidence, объяснение), scan_pairs, top_k
  evaluation/
    corpus.py     провенанс, разбиение, пары; проверка согласованности и утечки семейств
    metrics.py    матрица ошибок с неопределёнными, precision / recall / F1, выбор порога на tune
    experiment.py эксперимент по configs/experiment.json, версия отчёта, Markdown
  similarity_cli.py  команды similarity, topk, evaluate
  ...                модули ЛР 1 (приём, валидация, источники, анализаторы, CLI import / analyze)
data/corpus/      учебный корпус ЛР 2 (см. data/corpus/README.md)
configs/          experiment.json — конфигурации эксперимента
reports/          experiment.{json,md}, benchmark_{before,after}.json, profile_*.txt
scripts/          build_corpus, synthetic, benchmark, profile_similarity, defense_demo
tests/            ЛР 1 + similarity_features, similarity_compare, similarity_pipeline, evaluation, properties
```

## Как считается сходство

1. **Признаки.** Token baseline: значимые токены `tokenize` без комментариев и служебных токенов
   (`NEWLINE`, `NL`, `INDENT`, `DEDENT`, `ENCODING`, `ENDMARKER`). AST: метки узлов в прямом обходе,
   пользовательские имена заменены на `_0`, `_1`, … в порядке первого появления. Из последовательности
   строятся 3-граммы; у каждой хранится диапазон исходных строк.
2. **Шаблон.** Строка работы — строка шаблона, если её токены совпадают с токенами строки разрешённого
   шаблона (не короче 2 токенов). N-грамма шаблонная, если хотя бы одно её вхождение целиком лежит на
   строках шаблона. Строки шаблона определяются по токенам одинаково для обоих методов.
3. **Score** — Jaccard `|A ∩ B| / |A ∪ B|` по множествам n-грамм вне шаблона. `raw_score` — то же
   без исключения шаблона (для объяснения). Пустое объединение — `status = insufficient_data`,
   `score = null`. Некорректный код — `status = invalid_code`, `score = null`, понятная ошибка
   с номером строки; для AST можно включить откат на token (`token_fallback`, пара помечается `fallback`).
4. **Пары.** Сравниваются сдачи одного задания; self-match запрещён; пары версий одного студента
   имеют `kind = same_student` и сигнал `not_applicable`. Evidence — объединённые диапазоны строк
   общих n-грамм в обеих сдачах, `template_evidence` — строки общего шаблона.
5. **Сигнал.** `review_required` при `score >= threshold` означает только необходимость ручного разбора.
   Score не доказывает нарушение: общий источник, подсказка преподавателя, короткая задача с
   единственным естественным решением дают высокий score без нарушения.

### Ограничения нормализации AST

* Нумерация имён глобальная: перестановка функций или новое имя в начале файла сдвигает номера
  последующих имён и снижает сходство (тест `test_ast_global_numbering_limitation`, пары
  `renamed_reordered` в отчёте).
* Встроенные и импортированные имена, атрибуты и имена аргументов-ключей не нормализуются: замена
  `sum` на цикл или `Counter` на словарь видна как различие.
* Константы сохраняются: изменение литерала меняет признак.
* Эквивалентные конструкции (цикл и генератор) дают разные деревья; AST-метод не понимает семантику.
* Код с SyntaxError не разбирается; без `token_fallback` пара получает `score = null`.

## Индекс и память

`FeatureIndex` хранит для каждой сдачи последовательность n-грамм, диапазоны строк, флаги шаблона и
три множества (все, шаблонные, вне шаблона), но не исходный код. Память растёт линейно с суммарным
числом n-грамм: на синтетическом корпусе ≈ 276–286 байт на n-грамму, ≈ 40–45 КБ на сдачу из
~150 n-грамм (tracemalloc, `reports/profile_*.txt`). Потоковое чтение не делает индекс константным:
1000 сдач занимают ≈ 40 МБ. Полный перебор пар растёт квадратично с числом сдач задания.

## Принятые политики

* Схема сдачи — версия 1 из ЛР 1; повтор `submission_id` с тем же содержимым пропускается
  (`duplicates`), с другим — ошибка `conflict`.
* Сравнивается только поле `code`; поле `text` в сходство не входит.
* Порог выбирается только на наборе настройки; оценочные пары в выборе не участвуют.
* Версия отчёта эксперимента — хеш версии пакета, исходного кода, файлов корпуса и конфигураций;
  время запуска и платформа в неё не входят.

## Происхождение данных

`data/submissions.jsonl`, `data/invalid_submissions.jsonl`, `data/assignments.json` — данные ЛР 1
(публичные примеры ноутбука курса). Корпус ЛР 2 описан в [data/corpus/README.md](data/corpus/README.md):
12 публичных сдач и 25 вариантов, написанных для ЛР 2. Синтетические записи для замеров
(`scripts/synthetic.py`) используются только для нагрузки, не для оценки качества.

## Известные ограничения

* Корпус маленький (94 пары, 20 семейств); метрики неустойчивы и не переносятся на реальных студентов.
* Строки шаблона распознаются точным совпадением токенов строки; шаблон, переформатированный
  с переносом строк, не распознаётся.
* Полный перебор пар O(n²) внутри задания; индекс in-memory.
* Конкурентность не измерялась (появится в ЛР 3).
