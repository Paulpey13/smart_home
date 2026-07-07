"""Voice timers and reminders ('mets un minuteur de 10 minutes pour les pates')."""

import threading


class TimerManager:
    def __init__(self, speaker):
        self.speaker = speaker
        self._timers = {}
        self._lock = threading.Lock()
        self._counter = 0

    def set_timer(self, seconds, label):
        if seconds <= 0:
            return "Duree invalide pour le minuteur."
        with self._lock:
            self._counter += 1
            name = label or f"minuteur {self._counter}"
            timer = threading.Timer(seconds, self._fire, args=(name,))
            timer.daemon = True
            self._timers[name] = timer
            timer.start()
        minutes, secs = divmod(int(seconds), 60)
        duration = f"{minutes} minute(s)" if minutes else f"{secs} seconde(s)"
        if minutes and secs:
            duration = f"{minutes} minute(s) et {secs} seconde(s)"
        return f"Minuteur '{name}' lance pour {duration}."

    def _fire(self, name):
        with self._lock:
            self._timers.pop(name, None)
        self.speaker.say(f"Le minuteur {name} est termine.")

    def cancel_timer(self, label):
        with self._lock:
            # Exact name first, then substring.
            target = None
            if label in self._timers:
                target = label
            else:
                for name in self._timers:
                    if label.lower() in name.lower():
                        target = name
                        break
            if target is None:
                return f"Aucun minuteur trouve pour '{label}'. Actifs : {', '.join(self._timers) or 'aucun'}."
            self._timers.pop(target).cancel()
            return f"Minuteur '{target}' annule."

    def list_timers(self):
        with self._lock:
            if not self._timers:
                return "Aucun minuteur actif."
            return "Minuteurs actifs : " + ", ".join(self._timers)

    def cancel_all(self):
        with self._lock:
            for timer in self._timers.values():
                timer.cancel()
            self._timers.clear()
