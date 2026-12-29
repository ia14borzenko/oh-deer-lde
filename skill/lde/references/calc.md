# Расчёты LDE

Расчёт лежит в `calc/<ключ>/`. Для нового ключа используй строчные латинские буквы, цифры, дефис или подчёркивание. Пример для отдельного расчёта `wave`.

```toml
# calc/wave/calc.toml
title = "Период сигнала"
script = "script.py"
timeout = 120
inputs = []
outputs = ["wave.png", "values.json"]

[params]
freq = { value = 50.0, unit = "Гц", title = "Частота" }

[values]
period = { unit = "с", title = "Период" }
```

```python
# calc/wave/script.py
import numpy as np
import matplotlib.pyplot as plt
import lde_calc

freq = lde_calc.params()["freq"]
t = np.linspace(0, 2 / freq, 400)
fig, ax = plt.subplots()
ax.plot(t, np.sin(2 * np.pi * freq * t))
ax.set(xlabel="Время, с", ylabel="Амплитуда")
fig.savefig(lde_calc.out("wave.png"), dpi=200)
lde_calc.save_values(period=1 / freq)
```

- Через MCP используй `new_calc(key="wave", title="Период сигнала")`, замени оба файла примера, затем `update(calcs="wave")`. Проверь `list(what="values", name="wave")`. Параметр меняет `calc_set_param(calc="wave", name="freq", value="100")`. Значение передавай строкой.
- Числа вставляй как `{=wave.freq}` и `{=wave.period мс}`. При 50 Гц период равен 20 мс. Для рисунка используй `![Сигнал](calc/wave/out/wave.png){#fig:wave}` и ссылку `@fig:wave`.
- В `inputs` внеси файлы проекта, влияющие на расчёт, например `["data/raw.csv"]`. Получи путь через `lde_calc.path("data/raw.csv")`. Объявляй все обязательные выходы. `save_values` пишет в `values.json`, другой файл задаёт `_file="metrics.json"`.
- Запуск: `lde update` (всё устаревшее, в порядке зависимостей) или `lde update wave`.
  При явном указании ключа расчёт запускается повторно. Проверь также зависимости и итоговый `status`.
  Скрипт работает в копии каталога. При ошибке прошлые выходы сохраняются. Отключение сети зависит от поддержки `unshare -rn` и настройки `network`. Скрипту доступна файловая система пользователя.
- Актуальность — по содержимому скрипта, параметров и входов. `lde status` объясняет причину:
  «изменён параметр freq: 50 → 100».
- Для вложенных полей JSON используй точку, например `{=csa.migration.diff_edge_m}`. Параметры в тексте берутся из последнего успешного запуска.
- Происхождение данных показывают `lde info fig:wave` и `lde info wave`.
- Python по умолчанию — системный `python3` (numpy, matplotlib). Другой — `python = "/путь"` в calc.toml.
- Octave/MATLAB: `script = "main.m"` — запускается `octave-cli`; функции в отдельных `.m` рядом;
  `p = lde_params()` (структура), `print(gcf, lde_out('fig1.png'), '-dpng', '-r200')`,
  `lde_save_values('R0', 1150, 'real', s)` (числа с полной точностью; не jsonencode — он обнуляет < 1e-15),
  `lde_path('data/raw.csv')`. Обёртка на Python не нужна. Листинг программы в тексте —
  ```` ```matlab file=calc/slau/main.m ```` (текст из файла, не копия).
- Подписи осей на рисунках — по-русски, шрифт с засечками; без заголовка над графиком (подпись — в тексте).
