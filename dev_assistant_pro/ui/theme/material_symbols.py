# dev_assistant_pro/ui/theme/material_symbols.py
from .constants import FONT_FAMILY_ICONS  # Importar para consistência

# Nome da família da fonte como registrada pelo QFontDatabase.
# Este valor DEVE corresponder ao que é logado pelo __main__.py
# e ao que está em FONT_FAMILY_ICONS em constants.py
MATERIAL_SYMBOLS_FAMILY_NAME = FONT_FAMILY_ICONS

# --- Ícones para WelcomeDialogQt ---
# IMPORTANTE: Verifique os codepoints corretos no site https://fonts.google.com/icons
ICON_ROCKET_LAUNCH = "\uef69"
ICON_FOLDER_OPEN = "\ue2c8"
ICON_EXIT_TO_APP = "\ue879"
ICON_OPEN_IN_NEW = "\ue89e"  # Para "Abrir Selecionado"

# Adicione mais conforme necessário
ICON_SETTINGS = "\ue8b8"
ICON_SAVE = "\ue161"
