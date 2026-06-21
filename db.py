import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "game.db")

DIFFICULTY_COEFF = {"新手": 1, "普通": 1.5, "困难": 2, "专家": 3}


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS players (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nickname TEXT NOT NULL,
            phone TEXT NOT NULL,
            total_points INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS levels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            difficulty TEXT NOT NULL CHECK(difficulty IN ('新手','普通','困难','专家')),
            base_points INTEGER NOT NULL CHECK(base_points > 0),
            status TEXT NOT NULL DEFAULT '开放' CHECK(status IN ('开放','维修'))
        );
        CREATE TABLE IF NOT EXISTS challenge_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL REFERENCES players(id),
            level_id INTEGER NOT NULL REFERENCES levels(id),
            time_seconds INTEGER NOT NULL CHECK(time_seconds > 0),
            passed INTEGER NOT NULL CHECK(passed IN (0,1)),
            points_earned INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS prizes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            points_cost INTEGER NOT NULL CHECK(points_cost > 0)
        );
        CREATE TABLE IF NOT EXISTS redemption_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL REFERENCES players(id),
            prize_id INTEGER NOT NULL REFERENCES prizes(id),
            points_cost INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
    """)
    conn.commit()
    conn.close()


def create_player(nickname, phone):
    conn = get_conn()
    c = conn.cursor()
    c.execute("INSERT INTO players (nickname, phone) VALUES (?,?)", (nickname, phone))
    conn.commit()
    pid = c.lastrowid
    conn.close()
    return pid


def list_players():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM players ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_player(pid):
    conn = get_conn()
    row = conn.execute("SELECT * FROM players WHERE id=?", (pid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_level(name, difficulty, base_points, status="开放"):
    if difficulty not in DIFFICULTY_COEFF:
        raise ValueError(f"难度必须是以下之一: {list(DIFFICULTY_COEFF.keys())}")
    if status not in ("开放", "维修"):
        raise ValueError("状态必须是'开放'或'维修'")
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT INTO levels (name,difficulty,base_points,status) VALUES (?,?,?,?)",
        (name, difficulty, base_points, status),
    )
    conn.commit()
    lid = c.lastrowid
    conn.close()
    return lid


def list_levels():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM levels ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_level(lid, **kwargs):
    conn = get_conn()
    sets = []
    vals = []
    for k, v in kwargs.items():
        sets.append(f"{k}=?")
        vals.append(v)
    vals.append(lid)
    conn.execute(f"UPDATE levels SET {','.join(sets)} WHERE id=?", vals)
    conn.commit()
    conn.close()


def create_challenge(player_id, level_id, time_seconds, passed):
    conn = get_conn()
    try:
        c = conn.cursor()
        level = c.execute(
            "SELECT * FROM levels WHERE id=?", (level_id,)
        ).fetchone()
        if not level:
            return None, "关卡不存在"
        if level["status"] != "开放":
            return None, "关卡正在维修中，无法挑战"
        points_earned = 0
        if passed:
            coeff = DIFFICULTY_COEFF.get(level["difficulty"], 1)
            points_earned = int(level["base_points"] * coeff)
        c.execute(
            "INSERT INTO challenge_records (player_id,level_id,time_seconds,passed,points_earned) VALUES (?,?,?,?,?)",
            (player_id, level_id, time_seconds, 1 if passed else 0, points_earned),
        )
        if points_earned > 0:
            c.execute(
                "UPDATE players SET total_points = total_points + ? WHERE id=?",
                (points_earned, player_id),
            )
        conn.commit()
        rid = c.lastrowid
        return {"id": rid, "points_earned": points_earned}, None
    except Exception as e:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_prize(name, points_cost):
    conn = get_conn()
    c = conn.cursor()
    c.execute("INSERT INTO prizes (name,points_cost) VALUES (?,?)", (name, points_cost))
    conn.commit()
    pid = c.lastrowid
    conn.close()
    return pid


def list_prizes():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM prizes ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def redeem_prize(player_id, prize_id):
    conn = get_conn()
    try:
        c = conn.cursor()
        player = c.execute(
            "SELECT * FROM players WHERE id=?", (player_id,)
        ).fetchone()
        if not player:
            return None, "玩家不存在"
        prize = c.execute(
            "SELECT * FROM prizes WHERE id=?", (prize_id,)
        ).fetchone()
        if not prize:
            return None, "奖品不存在"
        cost = prize["points_cost"]
        if player["total_points"] < cost:
            return None, f"积分不足，还差{cost - player['total_points']}积分"
        c.execute(
            "UPDATE players SET total_points = total_points - ? WHERE id=?",
            (cost, player_id),
        )
        c.execute(
            "INSERT INTO redemption_records (player_id,prize_id,points_cost) VALUES (?,?,?)",
            (player_id, prize_id, cost),
        )
        conn.commit()
        rid = c.lastrowid
        return {"id": rid, "points_deducted": cost}, None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def player_challenge_history(player_id):
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT cr.*, l.name AS level_name, l.difficulty
        FROM challenge_records cr
        JOIN levels l ON cr.level_id = l.id
        WHERE cr.player_id = ?
        ORDER BY cr.created_at DESC
        """,
        (player_id,),
    ).fetchall()
    pass_counts = conn.execute(
        """
        SELECT l.name AS level_name, COUNT(*) AS pass_count
        FROM challenge_records cr
        JOIN levels l ON cr.level_id = l.id
        WHERE cr.player_id = ? AND cr.passed = 1
        GROUP BY cr.level_id
        """,
        (player_id,),
    ).fetchall()
    conn.close()
    return {
        "records": [dict(r) for r in rows],
        "pass_counts": [dict(r) for r in pass_counts],
    }


def monthly_stats():
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT l.difficulty,
               COUNT(*) AS challenge_count,
               SUM(CASE WHEN cr.passed = 1 THEN 1 ELSE 0 END) AS pass_count,
               CASE WHEN COUNT(*) > 0
                    THEN ROUND(SUM(CASE WHEN cr.passed=1 THEN 1 ELSE 0 END)*100.0/COUNT(*),2)
                    ELSE 0 END AS pass_rate
        FROM challenge_records cr
        JOIN levels l ON cr.level_id = l.id
        WHERE strftime('%Y-%m', cr.created_at) = strftime('%Y-%m', 'now', 'localtime')
        GROUP BY l.difficulty
        """
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_redemptions(player_id=None):
    conn = get_conn()
    if player_id:
        rows = conn.execute(
            """
            SELECT rr.*, p.nickname, pr.name AS prize_name
            FROM redemption_records rr
            JOIN players p ON rr.player_id = p.id
            JOIN prizes pr ON rr.prize_id = pr.id
            WHERE rr.player_id = ?
            ORDER BY rr.created_at DESC
            """,
            (player_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT rr.*, p.nickname, pr.name AS prize_name
            FROM redemption_records rr
            JOIN players p ON rr.player_id = p.id
            JOIN prizes pr ON rr.prize_id = pr.id
            ORDER BY rr.created_at DESC
            """
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
