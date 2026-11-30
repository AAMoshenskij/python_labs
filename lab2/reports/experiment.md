# Эксперимент: сравнение методов сходства (версия отчёта `64e610f38f44`)

Пакет 0.2.0 (код `d60028b4a3f3`), Python 3.15.2, Windows-11-10.0.26200-SP0. Шаблоны заданий: `b84ce2caf149`.

Корпус: 37 сдач, 35 студентов, 20 семейств. пары tune: 43 (derivation 13, template_only 17); пары eval: 51 (derivation 20, template_only 25).

Файлы корпуса (SHA-256, 12 символов): submissions `3fe8f3ab605f`, assignments `c36b71f4fc30`, provenance `db2fca214ee2`, split `3ea61d94f111`, pairs `3b83c5bf7f5e`.

## Итог на наборе оценки

| конфигурация | роль | порог (tune) | F1 tune | precision | recall | F1 | доля неопределённых |
| --- | --- | --- | --- | --- | --- | --- | --- |
| token | method | 0.2719 | 1.000 | 1.000 | 0.500 | 0.667 | 0.000 |
| ast | method | 0.5918 | 1.000 | 1.000 | 0.400 | 0.571 | 0.235 |
| token_no_template | ablation | 0.6196 | 0.818 | 1.000 | 0.300 | 0.462 | 0.000 |
| ast_no_template | ablation | 0.6957 | 1.000 | 1.000 | 0.400 | 0.571 | 0.235 |
| ast_token_fallback | ablation | 0.5918 | 1.000 | 1.000 | 0.550 | 0.710 | 0.000 |

Правило выбора порога: Кандидаты — середины между соседними различными score набора настройки (и минимальный score); выбирается максимум F1, при равенстве — меньший порог (сигнал означает только ручной разбор, поэтому при равном F1 предпочтителен больший recall).

## token: матрица ошибок (eval)

| истина \ исход | review_required | below_threshold | uncertain |
| --- | --- | --- | --- |
| derivation_relation=true | 10 | 10 | 0 |
| derivation_relation=false | 0 | 31 | 0 |

| отношение (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| common_origin | 11 | 11 | 4 | 0 | 0.393 | 0.494 |
| exact_copy | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| independent | 31 | 0 | 0 | 0 | 0.096 | 0.196 |
| reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed | 2 | 2 | 2 | 0 | 0.329 | 0.398 |
| renamed_modified | 1 | 1 | 0 | 0 | 0.202 | 0.317 |
| renamed_reformatted | 1 | 1 | 1 | 0 | 0.357 | 0.379 |
| renamed_reordered | 2 | 2 | 0 | 0 | 0.212 | 0.333 |
| syntax_error_copy | 1 | 1 | 1 | 0 | 0.929 | 0.944 |

| шаблон (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| other | 26 | 20 | 10 | 0 | 0.353 | 0.416 |
| template_only | 25 | 0 | 0 | 0 | 0.108 | 0.232 |

Ошибки и неопределённые результаты на eval:

- `pair-048` sub-015–sub-016 (renamed_reordered): **false_negative**, score=0.198, raw=0.214
- `pair-059` sub-020–sub-022 (renamed_reordered): **false_negative**, score=0.227, raw=0.452
- `pair-062` sub-021–sub-022 (common_origin): **false_negative**, score=0.227, raw=0.452
- `pair-071` sub-027–sub-030 (renamed_modified): **false_negative**, score=0.202, raw=0.317
- `pair-075` sub-028–sub-030 (common_origin): **false_negative**, score=0.202, raw=0.317
- `pair-079` sub-029–sub-030 (common_origin): **false_negative**, score=0.202, raw=0.317
- `pair-080` sub-029–sub-031 (common_origin): **false_negative**, score=0.262, raw=0.378
- `pair-081` sub-029–sub-032 (common_origin): **false_negative**, score=0.250, raw=0.357
- `pair-083` sub-030–sub-031 (common_origin): **false_negative**, score=0.183, raw=0.300
- `pair-084` sub-030–sub-032 (common_origin): **false_negative**, score=0.180, raw=0.288

## ast: матрица ошибок (eval)

| истина \ исход | review_required | below_threshold | uncertain |
| --- | --- | --- | --- |
| derivation_relation=true | 8 | 7 | 5 |
| derivation_relation=false | 0 | 24 | 7 |

| отношение (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| common_origin | 11 | 11 | 3 | 4 | 0.586 | 0.643 |
| exact_copy | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| independent | 31 | 0 | 0 | 7 | 0.161 | 0.230 |
| reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed | 2 | 2 | 2 | 0 | 1.000 | 1.000 |
| renamed_modified | 1 | 1 | 0 | 0 | 0.444 | 0.521 |
| renamed_reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed_reordered | 2 | 2 | 0 | 0 | 0.309 | 0.370 |
| syntax_error_copy | 1 | 1 | 0 | 1 | — | — |

| шаблон (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| other | 26 | 20 | 8 | 11 | 0.678 | 0.717 |
| template_only | 25 | 0 | 0 | 1 | 0.161 | 0.230 |

Ошибки и неопределённые результаты на eval:

- `pair-019` sub-004–sub-008 (independent): **uncertain**, score=—, raw=—
- `pair-024` sub-006–sub-008 (independent): **uncertain**, score=—, raw=—
- `pair-033` sub-008–sub-011 (independent): **uncertain**, score=—, raw=—
- `pair-034` sub-008–sub-014 (independent): **uncertain**, score=—, raw=—
- `pair-035` sub-008–sub-015 (independent): **uncertain**, score=—, raw=—
- `pair-036` sub-008–sub-016 (independent): **uncertain**, score=—, raw=—
- `pair-048` sub-015–sub-016 (renamed_reordered): **false_negative**, score=0.500, raw=0.500
- `pair-059` sub-020–sub-022 (renamed_reordered): **false_negative**, score=0.119, raw=0.240
- `pair-062` sub-021–sub-022 (common_origin): **false_negative**, score=0.119, raw=0.240
- `pair-071` sub-027–sub-030 (renamed_modified): **false_negative**, score=0.444, raw=0.521
- `pair-072` sub-027–sub-031 (syntax_error_copy): **uncertain**, score=—, raw=—
- `pair-075` sub-028–sub-030 (common_origin): **false_negative**, score=0.444, raw=0.521
- `pair-076` sub-028–sub-031 (common_origin): **uncertain**, score=—, raw=—
- `pair-079` sub-029–sub-030 (common_origin): **false_negative**, score=0.444, raw=0.521
- `pair-080` sub-029–sub-031 (common_origin): **uncertain**, score=—, raw=—
- `pair-083` sub-030–sub-031 (common_origin): **uncertain**, score=—, raw=—
- `pair-084` sub-030–sub-032 (common_origin): **false_negative**, score=0.396, raw=0.471
- `pair-086` sub-031–sub-032 (common_origin): **uncertain**, score=—, raw=—
- `pair-087` sub-031–sub-037 (independent, шаблон): **uncertain**, score=—, raw=—

## token_no_template: матрица ошибок (eval)

| истина \ исход | review_required | below_threshold | uncertain |
| --- | --- | --- | --- |
| derivation_relation=true | 6 | 14 | 0 |
| derivation_relation=false | 0 | 31 | 0 |

| отношение (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| common_origin | 11 | 11 | 3 | 0 | 0.494 | 0.494 |
| exact_copy | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| independent | 31 | 0 | 0 | 0 | 0.196 | 0.196 |
| reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed | 2 | 2 | 0 | 0 | 0.398 | 0.398 |
| renamed_modified | 1 | 1 | 0 | 0 | 0.317 | 0.317 |
| renamed_reformatted | 1 | 1 | 0 | 0 | 0.379 | 0.379 |
| renamed_reordered | 2 | 2 | 0 | 0 | 0.333 | 0.333 |
| syntax_error_copy | 1 | 1 | 1 | 0 | 0.944 | 0.944 |

| шаблон (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| other | 26 | 20 | 6 | 0 | 0.416 | 0.416 |
| template_only | 25 | 0 | 0 | 0 | 0.232 | 0.232 |

Ошибки и неопределённые результаты на eval:

- `pair-020` sub-004–sub-011 (renamed): **false_negative**, score=0.400, raw=0.400
- `pair-026` sub-006–sub-014 (renamed_reformatted): **false_negative**, score=0.379, raw=0.379
- `pair-048` sub-015–sub-016 (renamed_reordered): **false_negative**, score=0.214, raw=0.214
- `pair-059` sub-020–sub-022 (renamed_reordered): **false_negative**, score=0.452, raw=0.452
- `pair-062` sub-021–sub-022 (common_origin): **false_negative**, score=0.452, raw=0.452
- `pair-070` sub-027–sub-029 (renamed): **false_negative**, score=0.397, raw=0.397
- `pair-071` sub-027–sub-030 (renamed_modified): **false_negative**, score=0.317, raw=0.317
- `pair-074` sub-028–sub-029 (common_origin): **false_negative**, score=0.397, raw=0.397
- `pair-075` sub-028–sub-030 (common_origin): **false_negative**, score=0.317, raw=0.317
- `pair-079` sub-029–sub-030 (common_origin): **false_negative**, score=0.317, raw=0.317
- `pair-080` sub-029–sub-031 (common_origin): **false_negative**, score=0.378, raw=0.378
- `pair-081` sub-029–sub-032 (common_origin): **false_negative**, score=0.357, raw=0.357
- `pair-083` sub-030–sub-031 (common_origin): **false_negative**, score=0.300, raw=0.300
- `pair-084` sub-030–sub-032 (common_origin): **false_negative**, score=0.288, raw=0.288

## ast_no_template: матрица ошибок (eval)

| истина \ исход | review_required | below_threshold | uncertain |
| --- | --- | --- | --- |
| derivation_relation=true | 8 | 7 | 5 |
| derivation_relation=false | 0 | 24 | 7 |

| отношение (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| common_origin | 11 | 11 | 3 | 4 | 0.643 | 0.643 |
| exact_copy | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| independent | 31 | 0 | 0 | 7 | 0.230 | 0.230 |
| reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed | 2 | 2 | 2 | 0 | 1.000 | 1.000 |
| renamed_modified | 1 | 1 | 0 | 0 | 0.521 | 0.521 |
| renamed_reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed_reordered | 2 | 2 | 0 | 0 | 0.370 | 0.370 |
| syntax_error_copy | 1 | 1 | 0 | 1 | — | — |

| шаблон (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| other | 26 | 20 | 8 | 11 | 0.717 | 0.717 |
| template_only | 25 | 0 | 0 | 1 | 0.230 | 0.230 |

Ошибки и неопределённые результаты на eval:

- `pair-019` sub-004–sub-008 (independent): **uncertain**, score=—, raw=—
- `pair-024` sub-006–sub-008 (independent): **uncertain**, score=—, raw=—
- `pair-033` sub-008–sub-011 (independent): **uncertain**, score=—, raw=—
- `pair-034` sub-008–sub-014 (independent): **uncertain**, score=—, raw=—
- `pair-035` sub-008–sub-015 (independent): **uncertain**, score=—, raw=—
- `pair-036` sub-008–sub-016 (independent): **uncertain**, score=—, raw=—
- `pair-048` sub-015–sub-016 (renamed_reordered): **false_negative**, score=0.500, raw=0.500
- `pair-059` sub-020–sub-022 (renamed_reordered): **false_negative**, score=0.240, raw=0.240
- `pair-062` sub-021–sub-022 (common_origin): **false_negative**, score=0.240, raw=0.240
- `pair-071` sub-027–sub-030 (renamed_modified): **false_negative**, score=0.521, raw=0.521
- `pair-072` sub-027–sub-031 (syntax_error_copy): **uncertain**, score=—, raw=—
- `pair-075` sub-028–sub-030 (common_origin): **false_negative**, score=0.521, raw=0.521
- `pair-076` sub-028–sub-031 (common_origin): **uncertain**, score=—, raw=—
- `pair-079` sub-029–sub-030 (common_origin): **false_negative**, score=0.521, raw=0.521
- `pair-080` sub-029–sub-031 (common_origin): **uncertain**, score=—, raw=—
- `pair-083` sub-030–sub-031 (common_origin): **uncertain**, score=—, raw=—
- `pair-084` sub-030–sub-032 (common_origin): **false_negative**, score=0.471, raw=0.471
- `pair-086` sub-031–sub-032 (common_origin): **uncertain**, score=—, raw=—
- `pair-087` sub-031–sub-037 (independent, шаблон): **uncertain**, score=—, raw=—

## ast_token_fallback: матрица ошибок (eval)

| истина \ исход | review_required | below_threshold | uncertain |
| --- | --- | --- | --- |
| derivation_relation=true | 11 | 9 | 0 |
| derivation_relation=false | 0 | 31 | 0 |

| отношение (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| common_origin | 11 | 11 | 5 | 0 | 0.568 | 0.631 |
| exact_copy | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| independent | 31 | 0 | 0 | 0 | 0.134 | 0.192 |
| reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed | 2 | 2 | 2 | 0 | 1.000 | 1.000 |
| renamed_modified | 1 | 1 | 0 | 0 | 0.444 | 0.521 |
| renamed_reformatted | 1 | 1 | 1 | 0 | 1.000 | 1.000 |
| renamed_reordered | 2 | 2 | 0 | 0 | 0.309 | 0.370 |
| syntax_error_copy | 1 | 1 | 1 | 0 | 0.929 | 0.944 |

| шаблон (eval) | пар | derivation | review_required | uncertain | средний score | средний raw_score |
| --- | --- | --- | --- | --- | --- | --- |
| other | 26 | 20 | 11 | 0 | 0.520 | 0.555 |
| template_only | 25 | 0 | 0 | 0 | 0.155 | 0.227 |

Ошибки и неопределённые результаты на eval:

- `pair-048` sub-015–sub-016 (renamed_reordered): **false_negative**, score=0.500, raw=0.500
- `pair-059` sub-020–sub-022 (renamed_reordered): **false_negative**, score=0.119, raw=0.240
- `pair-062` sub-021–sub-022 (common_origin): **false_negative**, score=0.119, raw=0.240
- `pair-071` sub-027–sub-030 (renamed_modified): **false_negative**, score=0.444, raw=0.521
- `pair-075` sub-028–sub-030 (common_origin): **false_negative**, score=0.444, raw=0.521
- `pair-079` sub-029–sub-030 (common_origin): **false_negative**, score=0.444, raw=0.521
- `pair-080` sub-029–sub-031 (common_origin): **false_negative**, score=0.262, raw=0.378
- `pair-083` sub-030–sub-031 (common_origin): **false_negative**, score=0.183, raw=0.300
- `pair-084` sub-030–sub-032 (common_origin): **false_negative**, score=0.396, raw=0.471

