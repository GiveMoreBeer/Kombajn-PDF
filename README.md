# Kombajn PDF

Program na Windows do pracy z plikami PDF. Działa offline: pliki nie opuszczają komputera.

- **Studnia:** kolejne pliki w jednym miejscu, składanie, zapis jako jeden PDF, wydzielanie
- **Strony:** łączenie, dzielenie, kolejność, obracanie, kadrowanie, wstawianie, usuwanie
- **Edycja:** tekst, obrazy, linki, zakładki, znak wodny, nagłówki i stopki, numeracja
- **Komentarze:** zakreślenia, notatki, kształty, rysowanie, pieczątki
- **Formularze:** wypełnianie, tworzenie pól, spłaszczanie
- **Podpis i ochrona:** podpis odręczny i certyfikatem, hasło, zaczernianie, usuwanie metadanych
- **Narzędzia:** kompresja, strony na obrazy, wyciąganie tekstu i grafik, praca na wielu plikach

## Uruchomienie z kodu

    pip install -r requirements-dev.txt
    python -m kombajn
    python -m pytest -n 4

## Instalator

`python packaging/build.py` tworzy program w `dist/KombajnPDF`, a `packaging/kombajn.iss` (Inno Setup) instalator.
GitHub Actions robi oba kroki po każdej zmianie; instalator jest w zakładce Actions, w sekcji Artifacts.

## Układ kodu

- `kombajn/core`: operacje na PDF, bez interfejsu. Współrzędne zawsze w układzie widoku (`geometry.py`).
- `kombajn/ui`: okna. `document.py` zawiera listę zakładek i narzędzi.

Licencje użytych bibliotek trafiają do folderu `licencje` obok programu.
