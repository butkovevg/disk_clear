"""Перцептивные хэши: конвертация в 64-битное ЗНАКОВОЕ целое для SQLite.

Почему это нужно отдельным модулем:
    SQLite хранит INTEGER как signed 64-bit. Перцептивный хэш — это 64 бита без знака
    (0 .. 2^64-1). Если положить в колонку значение >= 2^63, SQLite сохранит его как REAL
    (потому что оно не влезает в INTEGER) и потеряет младшие биты — расстояния Хэмминга
    начнут врать, а дубли перестанут находиться.

    Решение: храним те же 64 бита, но интерпретируем как signed.
    Формула: unsigned >= 2^63  ->  unsigned - 2^64  (появляется минус).
    Обратно: signed < 0        ->  signed + 2^64.
    Битовое содержимое не меняется, x & ((1<<64)-1) восстанавливает исходное значение.
"""

from __future__ import annotations

MASK64 = (1 << 64) - 1
SIGN64 = 1 << 63
MOD64 = 1 << 64


def to_db_signed(hash64: int) -> int:
    """64-битный беззнаковый хэш -> значение для колонки INTEGER."""
    value = hash64 & MASK64
    return value - MOD64 if value >= SIGN64 else value


def from_db_signed(value: int) -> int:
    """Значение из колонки INTEGER -> 64-битный беззнаковый хэш."""
    return value + MOD64 if value < 0 else value


def hamming_distance(a: int, b: int) -> int:
    """Расстояние Хэмминга между двумя хэшами (0..64).

    Сравниваем беззнаковые представления: для XOR знак не важен, но так
    результат совпадает с тем, что ожидается в колонке hamming_distance
    (CHECK BETWEEN 0 AND 64).
    """
    return bin((from_db_signed(a) ^ from_db_signed(b)) & MASK64).count("1")
