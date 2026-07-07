"""Tools exposed to the LLM: house control, memory recall, timers."""

import json


class Toolbox:
    def __init__(self, controller, memory, timers):
        self.controller = controller
        self.memory = memory
        self.timers = timers
        # Set by the assistant before each turn so memory search does not
        # return the conversation currently happening.
        self.active_conversation_id = None

    def schemas(self):
        return [
            {
                "type": "function",
                "function": {
                    "name": "control_device",
                    "description": (
                        "Allumer, eteindre ou basculer un objet connecte de la maison "
                        "(prise, lampe, lumiere...). Le device peut etre designe par son "
                        "nom, sa cle ou un alias oral."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "device": {
                                "type": "string",
                                "description": "Nom ou alias du device tel que dit par l'utilisateur",
                            },
                            "action": {
                                "type": "string",
                                "enum": ["on", "off", "toggle"],
                            },
                        },
                        "required": ["device", "action"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_device_status",
                    "description": "Obtenir l'etat actuel d'un objet connecte (allume ou eteint, etc.).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "device": {"type": "string", "description": "Nom ou alias du device"}
                        },
                        "required": ["device"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "activate_scene",
                    "description": "Declencher une scene / ambiance (mode cinema, bonne nuit, reveil...).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "scene": {"type": "string", "description": "Nom ou alias de la scene"}
                        },
                        "required": ["scene"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_memory",
                    "description": (
                        "Rechercher dans les conversations passees (resumes et transcriptions). "
                        "A utiliser quand l'utilisateur fait reference a une discussion precedente."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Mots-cles de recherche (sujet, nom, date...)",
                            }
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_conversation",
                    "description": (
                        "Lire la transcription complete d'une conversation passee, "
                        "identifiee par son id (obtenu via search_memory ou les resumes du contexte)."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "conversation_id": {"type": "integer"}
                        },
                        "required": ["conversation_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "set_timer",
                    "description": "Lancer un minuteur qui annoncera sa fin a voix haute.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "seconds": {
                                "type": "integer",
                                "description": "Duree en secondes",
                            },
                            "label": {
                                "type": "string",
                                "description": "Nom court du minuteur (ex : 'pates')",
                            },
                        },
                        "required": ["seconds"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "cancel_timer",
                    "description": "Annuler un minuteur en cours par son nom.",
                    "parameters": {
                        "type": "object",
                        "properties": {"label": {"type": "string"}},
                        "required": ["label"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_timers",
                    "description": "Lister les minuteurs actifs.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
        ]

    def execute(self, name, args):
        """Run a tool and always return a string for the LLM."""
        try:
            if name == "control_device":
                return self.controller.set_power(args.get("device", ""), args.get("action", ""))
            if name == "get_device_status":
                return self.controller.get_status(args.get("device", ""))
            if name == "activate_scene":
                return self.controller.run_scene(args.get("scene", ""))
            if name == "search_memory":
                return self.memory.search(
                    args.get("query", ""),
                    exclude_conversation=self.active_conversation_id,
                )
            if name == "read_conversation":
                return self.memory.read_conversation(int(args.get("conversation_id", 0)))
            if name == "set_timer":
                return self.timers.set_timer(
                    int(args.get("seconds", 0)), args.get("label", "")
                )
            if name == "cancel_timer":
                return self.timers.cancel_timer(args.get("label", ""))
            if name == "list_timers":
                return self.timers.list_timers()
            return f"Outil inconnu : {name}"
        except Exception as e:
            return f"Erreur pendant l'execution de {name} : {e}"
