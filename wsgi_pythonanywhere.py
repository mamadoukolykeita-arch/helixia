# Fichier WSGI pour PythonAnywhere.
# Dans le dashboard PythonAnywhere > Web > "WSGI configuration file", remplace le contenu par :
# (adapte TON_UTILISATEUR et le chemin)
import sys, os
project = '/home/TON_UTILISATEUR/helixia'
if project not in sys.path:
    sys.path.insert(0, project)
os.environ.setdefault('DATABASE_URL', 'sqlite:////home/TON_UTILISATEUR/cellid.db')
os.environ.setdefault('SECRET_KEY', 'remplace-par-une-longue-valeur-aleatoire')
os.environ.setdefault('FORCE_HTTPS', '1')
from app import app as application
