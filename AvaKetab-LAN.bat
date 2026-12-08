@echo off
rem AvaKetab Studio - LAN mode: other PCs / phones on the office network can connect.
rem Windows Firewall may ask for permission the first time (allow "Private networks").
call "%~dp0AvaKetab.bat" --lan %*
