import sqlite3
def create(path):
    c = sqlite3.connect(path)
    try:
        c.executescript("""
        CREATE TABLE meta(epoch INTEGER NOT NULL);
        INSERT INTO meta VALUES(1);
        CREATE TABLE seen(epoch INTEGER, child TEXT, PRIMARY KEY(epoch,child));
        CREATE TABLE claims(epoch INTEGER PRIMARY KEY);
        """)
    finally:
        c.close()
