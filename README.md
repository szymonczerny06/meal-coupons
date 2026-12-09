# Meal Coupons

System kuponów na posiłki – 3 węzły (Docker Compose), podpisane operacje Ed25519.

## Uruchomienie

```
pip install -r requirements.txt
python cli.py init
docker compose up -d --build
python ui.py
```

Panel: http://localhost:8080 (albo CLI: `python cli.py -h`).

Czysty stan: `python cli.py reset`, potem znowu `init` i `docker compose up -d --build`.

Niezależna weryfikacja: `python verify.py <kupon>`.

Testy: `python -m pytest`.
