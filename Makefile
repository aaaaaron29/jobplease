.PHONY: install dev build run

install:
	pip install -r requirements.txt
	python -m playwright install chromium
	cd frontend && npm install

dev:
	invoke dev

build:
	cd frontend && npm run build

run: build
	python app.py
