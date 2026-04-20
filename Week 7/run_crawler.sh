#!/bin/bash
@echo off
cd "/Users/Eko/Downloads/Week 7"
call .venv\Scripts\activate
python autocrawling.py >> cron.log 2>&1
echo Crawler selesai: %date% %time% >> cron.log
