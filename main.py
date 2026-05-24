"""
Entry point — delegates to the persistent watchdog in python-app/.
Run this file to start the XAUUSD trading bot.
"""
import os
import sys

# Ensure the python-app directory is on the path
bot_dir = os.path.join(os.path.dirname(__file__), "python-app")
sys.path.insert(0, bot_dir)
os.chdir(bot_dir)

import watchdog
watchdog.main()
