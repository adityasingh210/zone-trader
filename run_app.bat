@echo off
cd /d %~dp0
python -c "import streamlit, pyarrow, numpy" 2>nul || python -m pip install --user --upgrade -r requirements.txt
python -m streamlit run app.py
pause
