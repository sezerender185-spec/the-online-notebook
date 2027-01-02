"""Parolalar Argon2id ile özetlenir (hash)."""
from django.contrib.auth.hashers import Argon2PasswordHasher


class Argon2idHasher(Argon2PasswordHasher):
    """OWASP önerisi: 19 MiB bellek, 2 tur, 1 iş parçacığı. Küçük sunucuya da uygundur."""

    memory_cost = 19456
    time_cost = 2
    parallelism = 1
