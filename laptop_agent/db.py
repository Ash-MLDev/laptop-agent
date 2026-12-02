import psycopg
from psycopg.rows import dict_row

from laptop_agent.config import DB


def connect():
    return psycopg.connect(**DB, row_factory=dict_row)
