# Open the Team 7 Equity Research Desk

Install Python 3.12. Open a terminal in this folder.

## macOS

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements_lab08.txt
.venv/bin/python -u -B lab05_page.py --port 8765
```

## Windows PowerShell

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements_lab08.txt
.venv/Scripts/python.exe -u -B lab05_page.py --port 8765
```

Open http://127.0.0.1:8765/. The page opens Shashank’s prepared KR report with
the saved Hold rating and the Decision Threshold control.

To run a new ticker, first copy .env.example to .env in this folder. Set
GOOGLE_API_KEY (or GEMINI_API_KEY) to your Google AI Studio key and SEC_USER_AGENT
to your name and email. The desk uses Gemini 3.5 Flash-Lite.
Keep .env private. Run research, then use Return to live run or Open latest report.
Each installation runs locally and saves its own reports.
