# Smart Home : Assistant vocal maison (facon Jarvis)

Assistant vocal pour toute la maison : wake word local ("Jarvis", "Ok Mistral"...),
comprehension et reponses via l'API Mistral, controle des objets connectes Tuya,
memoire long terme des conversations, scenes/ambiances, minuteurs.

## Fonctionnement

```
micro (en continu)
  └─ Vosk (local, hors ligne) ──> detection du wake word     [0 appel API en veille]
       └─ enregistrement de la commande (fin sur silence)
            └─ Voxtral STT ──> texte
                 └─ Mistral Large + outils ──> action / reponse
                      ├─ outils maison  : control_device, get_device_status, activate_scene
                      ├─ outils memoire : search_memory, read_conversation
                      ├─ minuteurs      : set_timer, cancel_timer, list_timers
                      └─ Voxtral TTS (voix clonee) ──> reponse a voix haute
```

Apres chaque reponse, une fenetre de "suite de conversation" reste ouverte
quelques secondes : on peut enchainer sans redire le wake word.

## Claps (claquements de mains)

Pendant la veille, le micro detecte aussi les sequences de claps, 100 % en
local (zero API) : un clap est un pic bref et large qui retombe en moins de
100 ms, ce qui le distingue de la parole. Le seuil s'adapte au bruit ambiant.

Configuration dans `config/assistant.yaml`, section `claps` :

```yaml
actions:
  2:                       # 2 claps : bascule la prise du salon
    - device: prise_salon
      action: toggle
  3:                       # 3 claps : scene bonne nuit
    - scene: bonne_nuit
```

Un clap isole est ignore volontairement (porte qui claque, objet qui tombe).
Calibrer avec `python main.py --mic-test` : chaque clap detecte s'affiche.

## Memoire long terme (economie de tokens)

Deux niveaux, stockes dans `data/memory.db` (SQLite) :

1. **Index leger** : chaque conversation terminee est resumee par `mistral-small`
   (2-3 phrases + mots-cles). Les derniers resumes sont injectes dans le prompt
   systeme : l'assistant "se souvient" des sujets recents pour quelques tokens.
2. **Archive complete** : toutes les transcriptions sont conservees. Si besoin,
   le LLM appelle `search_memory` (recherche plein texte FTS5) puis
   `read_conversation` pour relire le detail d'une discussion passee.

Une conversation est archivee apres 5 minutes d'inactivite (configurable) ou a
l'arret du programme.

## Structure du projet

```
smart_home/
├── main.py                  point d'entree
├── .env                     cles API (Mistral + Tuya), jamais versionne
├── config/
│   ├── assistant.yaml       wake words, modeles, voix, parametres audio, memoire
│   ├── devices.yaml         objets connectes : id Tuya, codes, alias oraux, pieces
│   └── scenes.yaml          scenes / ambiances (mode cinema, bonne nuit...)
├── assistant/
│   ├── core.py              boucle principale (wake -> STT -> LLM -> TTS)
│   ├── settings.py          chargement .env + YAML
│   ├── tools.py             definition des outils exposes au LLM
│   ├── timers.py            minuteurs vocaux
│   ├── audio/               micro, wake word (Vosk), enregistreur, haut-parleur
│   ├── brain/               client Mistral (STT, chat+outils, TTS, resumes) et prompts
│   ├── memory/              base SQLite des conversations (FTS5)
│   └── home/                client Tuya, registre devices/scenes, controleur
├── scripts/
│   └── tuya_inspect.py      liste l'etat et les commandes d'un device Tuya
├── tests/                   suite pytest (claps, memoire, audio, registre)
├── data/                    memory.db (cree automatiquement)
├── models/                  (optionnel) modele Vosk extrait manuellement
└── legacy/                  anciens prototypes
```

## Installation

```bash
pip install -r requirements.txt
python main.py
```

Au premier lancement, Vosk telecharge le modele francais automatiquement.
Sinon : telecharger `vosk-model-small-fr-0.22` sur https://alphacephei.com/vosk/models
et l'extraire dans `models/`.

Le `.env` doit contenir :

```
MISTRAL_API_KEY=...
ACCESS_ID=...        # Tuya IoT Platform
ACCESS_SECRET=...
DEVICE_ID=...        # utilise par ${DEVICE_ID} dans devices.yaml
```

## Utilisation

```bash
python main.py            # mode vocal complet
python main.py --text     # REPL texte, pratique pour tester outils et memoire
python main.py --no-tts   # vocal mais reponses ecrites seulement
python main.py --mic-test # calibre silence_threshold (niveau micro en direct)
```

## Optimisations de latence

- **Wake word en grammaire restreinte** : Vosk ne reconnait que les wake
  phrases (`wake.use_grammar`), detection plus fiable et moins de CPU.
- **Reponse streamee** : le LLM est appele en streaming ; chaque phrase
  terminee part immediatement en synthese vocale pendant que le modele
  continue d'ecrire, et la lecture est pipelinee (la phrase suivante se
  synthetise pendant que la precedente joue).
- **Tuya** : token pre-chauffe au demarrage, connexion HTTP reutilisee.
- **Archivage en arriere-plan** : le resume d'une conversation inactive ne
  bloque jamais la prise d'une nouvelle commande.
- **STT en memoire** (pas de fichier temporaire) et transcription sautee si
  aucun son au-dessus du seuil n'a ete capte.
- Les timings s'affichent apres chaque tour : `(stt 0.8s | reponse 2.1s)`.

Exemples a l'oral :
- "Jarvis, allume la lampe du salon"
- "Ok Mistral, mode cinema"
- "Jarvis, mets un minuteur de 10 minutes pour les pates"
- "Jarvis, de quoi on avait parle hier a propos de mon voyage ?"
- toute question generale (meteo du savoir, calculs, idees recette...)

## Ajouter un objet connecte

1. Recuperer son id sur la plateforme Tuya IoT (ou via l'app Smart Life).
2. Decouvrir ses codes de commande :
   `python scripts/tuya_inspect.py <device_id>`
3. Ajouter une entree dans `config/devices.yaml` avec ses `aliases` oraux.
4. (Optionnel) L'utiliser dans des scenes de `config/scenes.yaml`.

Aucun changement de code necessaire : le LLM decouvre les devices et scenes
via le prompt systeme, et `devices.yaml` / `scenes.yaml` sont recharges a
chaque nouvelle conversation (pas besoin de redemarrer).

## Tests

```bash
python -m pytest
```

## Changer le wake word

Editer `wake.phrases` dans `config/assistant.yaml`. Astuce : Vosk transcrit
parfois mal les noms propres, ajouter des variantes phonetiques proches
ameliore beaucoup la detection.
