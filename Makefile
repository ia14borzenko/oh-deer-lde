# Makefile — короткие обёртки (основной интерфейс — bin/lde).
SHELL := /bin/bash
LDE := ./bin/lde
PY := toolchain/venv/bin/python

.PHONY: help install doctor test test-agent-reports unit smoke screens skill

help:    ## показать цели
	@sed -n 's/^\([a-z-]*\):.*## \(.*\)/\1 — \2/p' Makefile

install: ## установить/проверить инструменты
	$(LDE) doctor --fix

doctor:  ## диагностика без установки
	$(LDE) doctor

unit:    ## юнит-тесты (разбор формата, числа, типографика)
	$(PY) -m unittest tests/unit/test_core.py tests/unit/test_distro.py

smoke:   ## сквозной сценарий на шаблоне lde init
	$(PY) tests/smoke.py

test: unit smoke ## быстрые тесты
	$(PY) tests/test_conflict.py
	$(PY) tests/ui/test_formula_inserts.py
	$(PY) tests/ui/test_double_save.py
	$(PY) tests/ui/test_paste_source.py
	$(PY) tests/test_tables_figures.py
	$(PY) tests/test_calc_octave.py
	$(PY) tests/test_import_project.py
	$(PY) tests/test_guap_layout.py

test-agent-reports: test ## обращения агентов, включая локальный сервер, MCP и Studio
	$(PY) tests/server/test_mcp.py
	env -u LDE_TEST_URL $(PY) tests/server/test_share_adopt.py
	$(PY) tests/ui/test_app_launch.py
	$(PY) tests/ui/test_agent_mcp.py
	$(PY) tests/ui/test_copy_source.py
	$(PY) tests/ui/test_settings_hyphenation.py

screens: ## скриншоты Studio на демо-проекте → docs/screens
	$(PY) tests/ui/screens.py

skill:   ## поставить/проверить скилл агента lde
	toolchain/install-skill.sh
	$(LDE) skill-status
