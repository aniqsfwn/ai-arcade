@echo off
rem Starts AI Arcade. Keep this window open while you play; closing it stops the games.
title AI Arcade
"%~dp0python\python.exe" "%~dp0launcher.py" %*
