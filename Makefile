.PHONY: help backend frontend install-backend install-frontend test build

help:
	@echo "PlanetHack-X"
	@echo ""
	@echo "  make install-backend   venv + pip"
	@echo "  make install-frontend  npm install"
	@echo "  make backend           FastAPI on :8020 (env from backend/.env.local)"
	@echo "  make frontend          Vite on :5176, proxies /x/api to :8020"
	@echo "  make test              backend tests"
	@echo "  make build             frontend build copied to backend/static"

install-backend:
	cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -q -r requirements.txt

install-frontend:
	cd frontend && npm install --no-audit --no-fund

backend:
	@cd backend && \
	  if [ ! -d .venv ]; then python3 -m venv .venv; fi && \
	  . .venv/bin/activate && \
	  pip install -q -r requirements.txt && \
	  uvicorn main:app --reload --host 127.0.0.1 --port 8020

frontend:
	cd frontend && npm run dev

test:
	@cd backend && \
	  if [ ! -d .venv ]; then python3 -m venv .venv; fi && \
	  . .venv/bin/activate && \
	  pip install -q -r requirements.txt && \
	  python -m pytest -q

build:
	cd frontend && npm run build
	rm -rf backend/static
	mkdir -p backend/static
	cp -a frontend/dist/. backend/static/
