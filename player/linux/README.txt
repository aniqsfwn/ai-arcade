AI Arcade, Player build for Linux

1. Unpack this archive anywhere:  tar -xzf AIArcade-linux.tar.gz
2. Run  sh install.sh . It copies the game to ~/.local/opt/ai-arcade and adds "AI Arcade" to the applications
   menu. Nothing else is installed: Python, Node.js and Docker are not needed.
3. Open "AI Arcade" from the applications menu. The first time, a small window (or the terminal, if there is no
   window system) asks for your OpenAI API key, with a "Test key" button, and, if you want "Forgot password" to
   work, an email address and its app password. You can also choose to play on the practice model with no key.
4. A browser tab opens at http://localhost:3100. Create an account, pick a game and play.
5. Keep the AI Arcade terminal open while you play. Closing it stops the games.

Your key and settings are saved only in your own folder, ~/.local/share/ai-arcade/settings.json.
To change the key later, run  ~/.local/opt/ai-arcade/ai-arcade.sh --setup
