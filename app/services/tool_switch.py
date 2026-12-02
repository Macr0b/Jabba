"""L'interrupteur d'un outil de l'appli (activé ou non dans l'Établi), rangé dans son propre fichier
d'état sous la clé « active ». Le même pour la Mémoire d'atelier, les Courses, les Tâches, les Papiers,
la Veille des pages et la Vidéothèque.

Sommaire :
  switch(read, write, lock) : (is_enabled, set_enabled) pour un outil, à partir de ses _read / _write
"""


def switch(read, write, lock):
    def is_enabled():
        return bool(read().get("active"))

    def set_enabled(enabled):
        with lock:
            state = read()
            state["active"] = bool(enabled)
            write(state)

    return is_enabled, set_enabled
