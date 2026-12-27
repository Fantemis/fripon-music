# Fripon Music 🎚️

Studio de séparation audio local, inspiré des consoles multipistes. **Les fichiers restent sur votre ordinateur** ; aucun compte ni clé API nécessaire.

- Upload MP3, WAV, FLAC, M4A, AAC, OGG/Opus ou AIFF (100 Mio, 10 minutes).
- Demucs 4 : voix, batterie, basse, autres.
- Demucs 6 (expérimental) : piano et guitare en plus. La qualité dépend du mix original ; les autres instruments restent groupés dans « Autres ».
- Lecteur Web Audio synchronisé à l'échantillon, forme d'onde, curseur de position, solo/mute, volume et gain principal.
- WAV par piste et export du mix, historique local, suppression des projets.
- Un lien YouTube/Spotify peut être conservé comme **référence uniquement**. Aucun téléchargement, streaming ou extraction depuis la plateforme : importez un fichier que vous êtes autorisé à traiter.
- La démo GitHub Pages utilise uniquement des signaux de test synthétiques et ne lance pas Demucs. L'IA fonctionne localement.

## Démarrage Windows (RTX 3080) ou Linux

Prérequis : Python 3.11 ou 3.12, FFmpeg et FFprobe sur le PATH, espace disque disponible (plusieurs Go pour PyTorch, modèles et WAV). Pour NVIDIA, pilote compatible CUDA 12.6 installé.

Windows : `winget install Gyan.FFmpeg` (rouvrir le terminal après installation). Linux Debian/Ubuntu : `sudo apt install ffmpeg python3-venv`.

PowerShell, depuis le dossier du projet :

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cu126
.\.venv\Scripts\python.exe -m pip install -r requirements-web.txt -r requirements-engine.txt
.\.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available())"
$env:STEMLAB_DEVICE="cuda"
.\.venv\Scripts\python.exe run.py
```

Ouvrir **http://127.0.0.1:8765**. Si CUDA n'est pas disponible, remplacer l'index `cu126` par `cpu` dans une nouvelle configuration d'environnement et omettre la variable CUDA (ou la définir à `cpu`).

Linux/macOS (CPU) :

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
# Linux :
pip install torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cpu
# macOS : à la place, pip install torch==2.8.0 torchaudio==2.8.0
pip install -r requirements-web.txt -r requirements-engine.txt
python run.py
```

Le premier traitement télécharge les poids officiels Demucs (pas les morceaux). Les fichiers audio restent locaux ; le modèle peut ensuite être réutilisé sans ce téléchargement. Aucun fichier de modèle téléversé par l'utilisateur n'est accepté. Demucs 4.0.1 dépend du comportement historique de chargement des **poids officiels intégrés à sa configuration** ; son sous-processus est configuré pour ce format. Les versions PyTorch/TorchAudio 2.8 sont épinglées pour compatibilité avec cette version archivée. Ne chargez pas de modèles tiers inconnus. Le serveur est conçu pour un usage individuel sur l'interface loopback, pas pour un accès Internet public.

## Architecture

- `stemlab/server.py` : FastAPI, validation des uploads/références, file d'attente 1 worker + 1 en attente, état JSON atomique, API des pistes.
- `stemlab/engine.py` : FFmpeg, contrôle durée/conteneur et séparation Demucs en sous-processus avec timeout, 4/6 pistes.
- `stemlab/static/` : HTML, CSS, JS sans dépendance frontend. Lecteur commun Web Audio et export WAV via OfflineAudioContext.
- Dossier `data/` : sessions et WAV, exclu de Git. Jusqu'à 20 projets. Supprimer un projet efface ses fichiers.
- Limitation : le navigateur décode les WAV en mémoire. Pour des chansons longues ou 6 pistes, privilégier un ordinateur ; sur iPhone, utiliser des extraits courts. Un modèle n'est pas capable d'isoler individuellement chaque instrument d'un orchestre.

## Tests

```bash
pip install -r requirements-test.txt
python -m unittest discover -s tests -v
node --check stemlab/static/app.js
```

Les tests API utilisent un moteur simulé et de vrais fichiers WAV de test pour contrôler le traitement et les endpoints. Une validation IA séparée avec des tonalités de test (aucune musique externe) a produit 4 et 6 WAV sur CPU. Les résultats d'une séparation réelle de musique varient.

## Démo et CI

GitHub Pages héberge le mixeur en version de démonstration ; le moteur Python ne s'exécute pas sur Pages. Lancez localement le logiciel pour séparer vos fichiers. La CI teste l'API et la syntaxe JS avant publication de la démo, sans télécharger les modèles ni audio.

Documentation : [Demucs](https://github.com/facebookresearch/demucs) · [PyTorch](https://pytorch.org/get-started/previous-versions/) · [Web Audio](https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API).
