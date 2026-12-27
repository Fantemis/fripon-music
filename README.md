# Fripon Music 🎚️

Studio de séparation audio local, inspiré des consoles multipistes. **Les fichiers restent sur votre ordinateur.**

[![Démo publique](https://img.shields.io/badge/D%C3%89MO-PUBLIQUE-c0f66c?style=for-the-badge)](https://fantemis.github.io/fripon-music/)

**[Tester Fripon Music en mode démo →](https://fantemis.github.io/fripon-music/)** — console, boucles, presets et parcours gamifié sur quatre signaux synthétiques. Aucun import de musique, aucune séparation IA, aucune donnée privée accessible. Aucun compte n'est nécessaire pour cette démo.

🔒 **Application complète privée :** seule l’identité GitHub **@Fantemis** (ID numérique immuable **26353209**, super administrateur) est acceptée. Pas d’inscription publique ni d'autre compte autorisé. Le moteur tourne exclusivement sur le PC du propriétaire, sans exposition Internet. Le PC n'est pas hébergé par GitHub Pages.

- Upload MP3, WAV, FLAC, M4A, AAC, OGG/Opus ou AIFF (100 Mio, 10 minutes).
- Demucs 4 : voix, batterie, basse, autres.
- Demucs 6 (expérimental) : piano et guitare en plus. La qualité dépend du mix original ; les autres instruments restent groupés dans « Autres ».
- Lecteur Web Audio synchronisé à l'échantillon, forme d'onde interactive, solo/mute, volume et gain principal.
- Presets complet / instrumental / voix seule ; boucle A–B native et vitesse de lecture 0,75–1,25× (la hauteur change également). Espace : lecture/pause ; flèches : ±5 s. L’export WAV conserve toute la durée à la vitesse originale.
- WAV par piste et export du mix, historique local, suppression des projets.
- Parcours Fripon : six missions quotidiennes, XP, six rangs, neuf trophées, défi hebdomadaire de trois journées actives et séries bienveillantes. Les récompenses viennent du temps réel de lecture avec une piste active et un onglet visible, pas des clics. L’écoute est comptabilisée jusqu’à 20 minutes/jour ; les XP de temps sont plafonnés à 10 minutes/jour. Les parcours réel et démo restent séparés dans le stockage local du navigateur ; ils ne sont pas synchronisés et ne mesurent pas le niveau musical.
- Un lien YouTube/Spotify peut être conservé comme **référence uniquement**. Aucun téléchargement, streaming ou extraction depuis la plateforme : importez un fichier que vous êtes autorisé à traiter.
- La démo GitHub Pages utilise uniquement des signaux de test synthétiques et ne lance pas Demucs. L'IA fonctionne localement.

## Authentification privée GitHub

La démo publique ne se connecte jamais au moteur privé. L'application réelle bloque toutes ses ressources, y compris les routes API et les WAV, tant qu'une session propriétaire GitHub valide n'a pas été créée. Sans identifiants OAuth configurés, elle reste verrouillée.

### Configuration pour le propriétaire

Créez une [application OAuth GitHub](https://github.com/settings/developers) dans **Developer settings → OAuth Apps → New OAuth App**. Consultez la [documentation GitHub officielle](https://docs.github.com/fr/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app). Pour un usage PC uniquement :

- Nom : Fripon Music (local)
- Homepage URL : `http://127.0.0.1:8765`
- Authorization callback URL : `http://127.0.0.1:8765/auth/callback`

Pour le mode iPhone via Tailscale, utilisez exactement l'adresse HTTPS affichée par le lanceur quand le PC est connecté, avec `/auth/callback` à la fin. Ne choisissez pas d'adresse fictive. Une OAuth App a une URL de callback enregistrée : créez une application OAuth distincte si vous alternez les modes PC et Tailscale. N'activez pas Device Flow et n'ajoutez pas de scope de dépôt. GitHub vérifiera l'identité à chaque connexion.

Récupérez le **Client ID** et générez le **Client Secret**. Le lanceur Windows les demande au démarrage (secret masqué) ou les lit dans les variables du processus `STEMLAB_GITHUB_CLIENT_ID` et `STEMLAB_GITHUB_CLIENT_SECRET`. Ne partagez jamais le secret, ne le mettez pas dans le dépôt, une archive, un formulaire client ou une commande enregistrée. Il est transmis au serveur local uniquement.

La connexion utilise le flux GitHub Authorization Code avec état anti-CSRF et PKCE S256. Le serveur vérifie l'ID numérique via `GET https://api.github.com/user` et ne garde pas le jeton GitHub ni le profil. Cookie de session opaque HttpOnly/SameSite=Lax, Secure en mode HTTPS, session en mémoire au maximum 8 h, invalidée à la déconnexion ou au redémarrage. Toutes les écritures exigent une origine exacte. En local, HTTP est permis exclusivement sur 127.0.0.1 ; en distant, Tailscale HTTPS et son identité propriétaire restent aussi obligatoires.

**Mise en service :** la configuration OAuth effective, la vraie URL Tailscale et le test de connexion GitHub doivent être réalisés avec le PC du propriétaire connecté. Les tests du dépôt simulent l'identité GitHub ; aucune vraie clé n'est requise pour la CI.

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
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-FriponMusic.ps1
```

Ouvrir **http://127.0.0.1:8765** puis « Se connecter avec GitHub ». Si CUDA n'est pas disponible, remplacer l'index `cu126` par `cpu` dans une nouvelle configuration d'environnement et relancer le script avec `-Device cpu`.

Linux/macOS (CPU) :

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
# Linux :
pip install torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cpu
# macOS : à la place, pip install torch==2.8.0 torchaudio==2.8.0
pip install -r requirements-web.txt -r requirements-engine.txt
read -r -p "GitHub OAuth Client ID : " STEMLAB_GITHUB_CLIENT_ID
read -r -s -p "GitHub OAuth Client Secret : " STEMLAB_GITHUB_CLIENT_SECRET; echo
export STEMLAB_GITHUB_CLIENT_ID STEMLAB_GITHUB_CLIENT_SECRET
python run.py
unset STEMLAB_GITHUB_CLIENT_ID STEMLAB_GITHUB_CLIENT_SECRET
```

Le premier traitement télécharge les poids officiels Demucs (pas les morceaux). Les fichiers audio restent locaux ; le modèle peut ensuite être réutilisé sans ce téléchargement. Aucun fichier de modèle téléversé par l'utilisateur n'est accepté. Demucs 4.0.1 dépend du comportement historique de chargement des **poids officiels intégrés à sa configuration** ; son sous-processus est configuré pour ce format. Les versions PyTorch/TorchAudio 2.8 sont épinglées pour compatibilité avec cette version archivée. Ne chargez pas de modèles tiers inconnus. Le serveur est conçu pour un usage individuel sur l'interface loopback, pas pour un accès Internet public.

## Architecture

- `stemlab/auth.py` : GitHub OAuth propriétaire et sessions serveur à durée limitée.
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
node --test tests/journey.test.js
```

Les tests OAuth utilisent des identités simulées et des sessions réelles, avec refus des comptes non autorisés, état falsifié, rejeu, expiration et déconnexion. Les tests API utilisent un moteur simulé et de vrais fichiers WAV de test pour contrôler le traitement et les endpoints. Une validation IA séparée avec des tonalités de test (aucune musique externe) a produit 4 et 6 WAV sur CPU. Les résultats d'une séparation réelle de musique varient.

## Démo et CI

[**Démo publique**](https://fantemis.github.io/fripon-music/) : GitHub Pages héberge uniquement le mixeur statique en version de démonstration ; le moteur Python ne s'exécute pas sur Pages. Le propriétaire peut lancer localement le logiciel pour séparer ses fichiers, après connexion GitHub. La CI teste l'API et la syntaxe JS avant publication de la démo, sans télécharger les modèles ni audio.

Documentation : [Demucs](https://github.com/facebookresearch/demucs) · [PyTorch](https://pytorch.org/get-started/previous-versions/) · [Web Audio](https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API).

## Accès privé depuis un iPhone (Tailscale Serve + RTX)

La démo GitHub Pages reste publique ; l'application complète s'exécute sur votre PC Windows. Aucun port de la box à ouvrir. Le serveur ne doit jamais être déployé via Tailscale Funnel.

1. Installez [Tailscale sur Windows et iOS](https://tailscale.com/download) et connectez les deux appareils au **même compte personnel**, avec MagicDNS/HTTPS activés. Si le réseau Tailscale comprend d'autres personnes, le backend refuse les utilisateurs autres que le compte détecté sur le PC.
2. Depuis le dossier du projet, en PowerShell, au premier démarrage (Python 3.12 et FFmpeg requis) :

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-FriponMusic.ps1 -Install -Remote
   ```

   Cette option d'exécution ne modifie pas la politique globale. Les lancements suivants :

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-FriponMusic.ps1 -Remote
   ```

3. Dans un deuxième PowerShell administrateur, vérifiez que le port HTTPS 8443 n'est pas déjà utilisé par une autre configuration Serve/Funnel. Si libre :

   ```powershell
   tailscale serve status
   tailscale serve --https=8443 http://127.0.0.1:8765
   ```

   Si Tailscale demande d'activer HTTPS, suivez le lien officiel indiqué par son CLI. Un certificat HTTPS peut rendre le nom DNS de la machine visible dans les journaux publics de certificats. N'utilisez pas Funnel, ne partagez pas les identifiants.

4. Avec Tailscale actif sur l'iPhone, ouvrez dans Safari **l'URL exacte affichée par le script et Tailscale Serve** (par exemple `https://example-pc.example-tailnet.ts.net:8443`, non réelle). Connectez-vous avec le compte GitHub propriétaire. L’application complète autorise ensuite l’import et la séparation. Ajoutez-la à l'écran d'accueil si souhaité. Le PC, les deux processus et la connexion Tailscale doivent rester actifs. Arrêtez les deux terminaux avec Ctrl+C quand vous n'en avez plus besoin.

**Sécurité** : le serveur Python reste sur `127.0.0.1`, avec un port dédié. En mode distant, il refuse toutes les ressources (y compris les fichiers audio) sans identité `Tailscale-User-Login` correspondant exactement au compte configuré, et exige l'origine HTTPS exacte pour toute écriture. Les identités sont ajoutées par Tailscale Serve qui retire celles fournies par le client. N'exposez jamais ce backend à Internet ni au réseau local brut ; ne lancez pas Uvicorn sur 0.0.0.0. Le mode distant n'autorise pas les appareils tagués ni l'accès local brut sans l'identité Serve. Les deux variables d'environnement sont détectées par le lanceur ; elles ne sont pas publiées dans Git.

[Documentation officielle Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve).
