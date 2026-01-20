import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'database', 'dawachat.db')

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_default_menus(conn):
    cursor = conn.cursor()
    
    default_menus = [
        {'name': '用户管理', 'url': 'admin.user_list', 'icon': 'layui-icon-user', 'sort_order': 1},
        {'name': '房间管理', 'url': 'admin.room_list', 'icon': 'layui-icon-home', 'sort_order': 2},
        {'name': 'WS服务器管理', 'url': 'admin.server_list', 'icon': 'layui-icon-engine', 'sort_order': 3},
        {'name': 'AI模型引擎', 'url': 'admin.ai_model_list', 'icon': 'layui-icon-read', 'sort_order': 4},
        {'name': '接口管理', 'url': 'admin.interface_list', 'icon': 'layui-icon-link', 'sort_order': 5},
        {'name': '菜单管理', 'url': 'admin.menu_list', 'icon': 'layui-icon-app', 'sort_order': 6},
        {'name': '角色管理', 'url': 'admin.role_list', 'icon': 'layui-icon-group', 'sort_order': 7},
        {'name': '管理员管理', 'url': 'admin.admin_list', 'icon': 'layui-icon-friends', 'sort_order': 8}
    ]
    
    for menu in default_menus:
        # Check if menu exists (by name)
        cursor.execute('SELECT id FROM menus WHERE name = ?', (menu['name'],))
        existing = cursor.fetchone()
        if not existing:
            cursor.execute('''
                INSERT INTO menus (name, url, icon, sort_order) 
                VALUES (?, ?, ?, ?)
            ''', (menu['name'], menu['url'], menu['icon'], menu['sort_order']))
            
    conn.commit()

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_banned BOOLEAN DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Check if is_banned column exists in users (for existing db)
    cursor.execute("PRAGMA table_info(users)")
    columns = [column[1] for column in cursor.fetchall()]
    if 'is_banned' not in columns:
        cursor.execute('ALTER TABLE users ADD COLUMN is_banned BOOLEAN DEFAULT 0')

    # Admins table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create default admin if not exists
    try:
        admin_user = 'RYDS'
        admin_pass = '1709'
        admin_hash = generate_password_hash(admin_pass)
        cursor.execute("INSERT INTO admins (username, password_hash) VALUES (?, ?)", (admin_user, admin_hash))
    except sqlite3.IntegrityError:
        pass # Already exists

    # Admin Roles Junction Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admin_roles (
            admin_id INTEGER,
            role_id INTEGER,
            PRIMARY KEY (admin_id, role_id),
            FOREIGN KEY (admin_id) REFERENCES admins (id) ON DELETE CASCADE,
            FOREIGN KEY (role_id) REFERENCES roles (id) ON DELETE CASCADE
        )
    ''')

    # Rooms table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            room_code TEXT UNIQUE,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Check if room_code column exists in rooms (for existing db)
    cursor.execute("PRAGMA table_info(rooms)")
    columns = [column[1] for column in cursor.fetchall()]
    if 'room_code' not in columns:
        # SQLite doesn't support adding UNIQUE columns directly via ALTER TABLE
        # So we add it without UNIQUE constraint first, fill data, and then we strictly enforce it via code or recreate table (recreation is too complex for this hotfix)
        # For now, we just add the column. UNIQUE constraint is enforced by application logic and new table creation.
        cursor.execute('ALTER TABLE rooms ADD COLUMN room_code TEXT')
        
        # Generate room codes for existing rooms
        cursor.execute('SELECT id FROM rooms WHERE room_code IS NULL')
        existing_rooms = cursor.fetchall()
        import random
        for room in existing_rooms:
            code = str(random.randint(100000, 999999))
            cursor.execute('UPDATE rooms SET room_code = ? WHERE id = ?', (code, room['id']))
            
        # Create a unique index manually if possible, or ignore for now since app logic handles it
        try:
            cursor.execute('CREATE UNIQUE INDEX idx_rooms_room_code ON rooms(room_code)')
        except:
            pass
    
    # Room Members table (New)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS room_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            role TEXT DEFAULT 'member',  -- owner, admin, member
            is_muted BOOLEAN DEFAULT 0,
            last_read_message_id INTEGER DEFAULT 0,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (room_id) REFERENCES rooms (id),
            FOREIGN KEY (user_id) REFERENCES users (id),
            UNIQUE(room_id, user_id)
        )
    ''')

    # Check for missing columns in room_members (for existing db)
    cursor.execute("PRAGMA table_info(room_members)")
    columns = [column[1] for column in cursor.fetchall()]
    if 'role' not in columns:
        cursor.execute("ALTER TABLE room_members ADD COLUMN role TEXT DEFAULT 'member'")
    if 'is_muted' not in columns:
        cursor.execute("ALTER TABLE room_members ADD COLUMN is_muted BOOLEAN DEFAULT 0")
    if 'last_read_message_id' not in columns:
        cursor.execute("ALTER TABLE room_members ADD COLUMN last_read_message_id INTEGER DEFAULT 0")
    
    # Room Bans table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS room_bans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            banned_by INTEGER NOT NULL,
            reason TEXT,
            banned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (room_id) REFERENCES rooms (id),
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (banned_by) REFERENCES users (id),
            UNIQUE(room_id, user_id)
        )
    ''')
    
    # Messages table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            msg_type TEXT DEFAULT 'text',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (room_id) REFERENCES rooms (id),
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    
    # Friends table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS friends (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            friend_id INTEGER NOT NULL,
            status TEXT DEFAULT 'accepted',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (friend_id) REFERENCES users (id),
            UNIQUE(user_id, friend_id)
        )
    ''')

    # WS Servers table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ws_servers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # AI Models table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ai_models (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            api_url TEXT NOT NULL,
            api_key TEXT NOT NULL,
            system_prompt TEXT,
            model_identifier TEXT DEFAULT 'gpt-3.5-turbo',
            token_usage INTEGER DEFAULT 0,
            is_enabled BOOLEAN DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Interface Management table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS api_interfaces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            command TEXT UNIQUE NOT NULL,
            url TEXT NOT NULL,
            token TEXT,
            is_enabled BOOLEAN DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Menus table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS menus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT,
            icon TEXT,
            sort_order INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Roles table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Role-Menus Association table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS role_menus (
            role_id INTEGER NOT NULL,
            menu_id INTEGER NOT NULL,
            PRIMARY KEY (role_id, menu_id),
            FOREIGN KEY (role_id) REFERENCES roles (id) ON DELETE CASCADE,
            FOREIGN KEY (menu_id) REFERENCES menus (id) ON DELETE CASCADE
        )
    ''')
    
    # Initialize default menus
    init_default_menus(conn)

    # Check if model_identifier column exists in ai_models (for existing db)
    cursor.execute("PRAGMA table_info(ai_models)")
    columns = [column[1] for column in cursor.fetchall()]
    if 'model_identifier' not in columns:
        cursor.execute("ALTER TABLE ai_models ADD COLUMN model_identifier TEXT DEFAULT 'gpt-3.5-turbo'")


    # Create default public room
    try:
        cursor.execute("INSERT INTO rooms (name, description) VALUES (?, ?)", ('如屿得水猫猫队', 'Default Public Room'))
    except sqlite3.IntegrityError:
        pass

    conn.commit()
    conn.close()

def count_messages_today():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM messages WHERE date(created_at) = date('now', 'localtime')")
    count = cursor.fetchone()[0]
    conn.close()
    return count

def get_messages_stats_last_7_days():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT date(created_at) as date, COUNT(*) as count 
        FROM messages 
        WHERE created_at >= date('now', '-6 days')
        GROUP BY date(created_at)
        ORDER BY date(created_at)
    """)
    stats = cursor.fetchall()
    conn.close()
    return [dict(s) for s in stats]

def get_active_rooms_today(limit=5):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.name, COUNT(m.id) as msg_count 
        FROM rooms r
        JOIN messages m ON r.id = m.room_id
        WHERE date(m.created_at) = date('now', 'localtime')
        GROUP BY r.id
        ORDER BY msg_count DESC
        LIMIT ?
    """, (limit,))
    stats = cursor.fetchall()
    conn.close()
    return [dict(s) for s in stats]

def get_recent_alerts(limit=10):
    # Simulated alert system: Find messages with specific keywords
    # In a real system, this would query a separate 'alerts' table or 'audit_logs'
    keywords = ['fuck', 'shit', 'banned', 'illegal', 'danger', '笨蛋', '傻瓜']
    keyword_conditions = " OR ".join([f"content LIKE '%{k}%'" for k in keywords])
    
    conn = get_db_connection()
    cursor = conn.cursor()
    query = f"""
        SELECT m.id, u.username, r.name as room_name, m.content, m.created_at
        FROM messages m
        JOIN users u ON m.user_id = u.id
        JOIN rooms r ON m.room_id = r.id
        WHERE {keyword_conditions}
        ORDER BY m.created_at DESC
        LIMIT ?
    """
    cursor.execute(query, (limit,))
    alerts = cursor.fetchall()
    conn.close()
    return [dict(a) for a in alerts]

def get_room_distribution():
    conn = get_db_connection()
    cursor = conn.cursor()
    # Count members per room
    cursor.execute("""
        SELECT r.name, COUNT(rm.user_id) as member_count
        FROM rooms r
        LEFT JOIN room_members rm ON r.id = rm.room_id
        GROUP BY r.id
        ORDER BY member_count DESC
    """)
    stats = cursor.fetchall()
    conn.close()
    return [dict(s) for s in stats]

# User Management
def register_user(username, password):
    conn = get_db_connection()
    cursor = conn.cursor()
    password_hash = generate_password_hash(password)
    try:
        cursor.execute('INSERT INTO users (username, password_hash) VALUES (?, ?)', (username, password_hash))
        conn.commit()
        user_id = cursor.lastrowid
        return user_id
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()

# WS Server Management
def add_ws_server(name, url):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('INSERT INTO ws_servers (name, url) VALUES (?, ?)', (name, url))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error adding server: {e}")
        return False
    finally:
        conn.close()

def delete_ws_server(server_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM ws_servers WHERE id = ?', (server_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting server: {e}")
        return False
    finally:
        conn.close()

def get_ws_servers_paginated(page, per_page):
    conn = get_db_connection()
    cursor = conn.cursor()
    offset = (page - 1) * per_page
    cursor.execute('SELECT * FROM ws_servers ORDER BY created_at DESC LIMIT ? OFFSET ?', (per_page, offset))
    servers = cursor.fetchall()
    conn.close()
    return [dict(s) for s in servers]

def count_ws_servers():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM ws_servers')
    count = cursor.fetchone()[0]
    conn.close()
    return count

def get_all_ws_servers():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM ws_servers ORDER BY name ASC')
    servers = cursor.fetchall()
    conn.close()
    return [dict(s) for s in servers]

# AI Model Management
def add_ai_model(name, api_url, api_key, system_prompt, model_identifier='gpt-3.5-turbo'):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO ai_models (name, api_url, api_key, system_prompt, model_identifier) 
            VALUES (?, ?, ?, ?, ?)
        ''', (name, api_url, api_key, system_prompt, model_identifier))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error adding AI model: {e}")
        return False
    finally:
        conn.close()

def update_ai_model(model_id, name, api_url, api_key, system_prompt, model_identifier):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE ai_models 
            SET name = ?, api_url = ?, api_key = ?, system_prompt = ?, model_identifier = ?
            WHERE id = ?
        ''', (name, api_url, api_key, system_prompt, model_identifier, model_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating AI model: {e}")
        return False
    finally:
        conn.close()

def toggle_ai_model(model_id, is_enabled):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('UPDATE ai_models SET is_enabled = ? WHERE id = ?', (1 if is_enabled else 0, model_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error toggling AI model: {e}")
        return False
    finally:
        conn.close()

def delete_ai_model(model_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM ai_models WHERE id = ?', (model_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting AI model: {e}")
        return False
    finally:
        conn.close()

def get_ai_models_paginated(page, per_page):
    conn = get_db_connection()
    cursor = conn.cursor()
    offset = (page - 1) * per_page
    cursor.execute('SELECT * FROM ai_models ORDER BY created_at DESC LIMIT ? OFFSET ?', (per_page, offset))
    models = cursor.fetchall()
    conn.close()
    return [dict(m) for m in models]

def count_ai_models():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM ai_models')
    count = cursor.fetchone()[0]
    conn.close()
    return count

def get_or_create_bot_user(username="内小妹"):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
    user = cursor.fetchone()
    
    if user:
        conn.close()
        return dict(user)
        
    # Create if not exists
    # Use a dummy password hash
    dummy_hash = 'pbkdf2:sha256:260000$dummy$dummy'
    try:
        cursor.execute('INSERT INTO users (username, password_hash) VALUES (?, ?)', (username, dummy_hash))
        conn.commit()
        user_id = cursor.lastrowid
        conn.close()
        return {'id': user_id, 'username': username}
    except Exception as e:
        print(f"Error creating bot user: {e}")
        conn.close()
        return None

def get_enabled_ai_model():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM ai_models WHERE is_enabled = 1 ORDER BY created_at DESC LIMIT 1')
    model = cursor.fetchone()
    conn.close()
    return dict(model) if model else None

def get_ai_model_by_id(model_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM ai_models WHERE id = ?', (model_id,))
    model = cursor.fetchone()
    conn.close()
    return dict(model) if model else None

def increment_token_usage(model_id, tokens):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('UPDATE ai_models SET token_usage = token_usage + ? WHERE id = ?', (tokens, model_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error incrementing token usage: {e}")
        return False
    finally:
        conn.close()

def authenticate_user(username, password):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
    user = cursor.fetchone()
    conn.close()
    
    if user and check_password_hash(user['password_hash'], password):
        # Check if banned
        if 'is_banned' in user.keys() and user['is_banned']:
             return "BANNED"
        return user
    return None

def get_user_by_id(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))
    user = cursor.fetchone()
    conn.close()
    return user

def get_user_by_username(username):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
    user = cursor.fetchone()
    conn.close()
    return user

# Room Management
def create_room(name, description="", owner_id=None, room_code=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        if not room_code:
            import random
            room_code = str(random.randint(100000, 999999))
            
        cursor.execute('INSERT INTO rooms (name, description, room_code) VALUES (?, ?, ?)', (name, description, room_code))
        room_id = cursor.lastrowid
        
        if owner_id:
             cursor.execute('INSERT INTO room_members (room_id, user_id, role) VALUES (?, ?, ?)', (room_id, owner_id, 'owner'))
        
        conn.commit()
        return room_id, room_code
    except sqlite3.IntegrityError:
        return None, None
    finally:
        conn.close()

def join_room(user_id, room_name=None, room_code=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    room = None
    if room_code:
        cursor.execute('SELECT id FROM rooms WHERE room_code = ?', (room_code,))
        room = cursor.fetchone()
    elif room_name:
        cursor.execute('SELECT id FROM rooms WHERE name = ?', (room_name,))
        room = cursor.fetchone()
        
    if not room:
        conn.close()
        return False, "Room not found"
        
    room_id = room['id']
    
    # Check ban
    cursor.execute('SELECT id FROM room_bans WHERE room_id = ? AND user_id = ?', (room_id, user_id))
    if cursor.fetchone():
        conn.close()
        return False, "You are banned from this room"

    try:
        cursor.execute('INSERT INTO room_members (room_id, user_id) VALUES (?, ?)', (room_id, user_id))
        conn.commit()
        conn.close()
        return True, "Joined successfully"
    except sqlite3.IntegrityError:
        conn.close()
        return True, "Already joined"

def get_user_rooms(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    query = '''
        SELECT r.id, r.name, r.description, r.room_code,
               COALESCE(MAX(m.created_at), r.created_at) as last_activity,
               (SELECT content FROM messages WHERE room_id = r.id ORDER BY created_at DESC LIMIT 1) as last_message,
               (SELECT COUNT(*) FROM messages m2 
                WHERE m2.room_id = r.id 
                AND m2.id > COALESCE((SELECT last_read_message_id FROM room_members WHERE room_id = r.id AND user_id = ?), 0)
               ) as unread_count
        FROM rooms r
        LEFT JOIN messages m ON r.id = m.room_id
        LEFT JOIN room_members rm ON r.id = rm.room_id
        WHERE r.name = '如屿得水猫猫队' OR rm.user_id = ?
        GROUP BY r.id
        ORDER BY last_activity DESC
    '''
    
    cursor.execute(query, (user_id, user_id))
    rooms = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rooms]

# Moderation Helpers
def get_room_member_info(room_id, user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT role, is_muted, last_read_message_id FROM room_members WHERE room_id = ? AND user_id = ?', (room_id, user_id))
    info = cursor.fetchone()
    conn.close()
    return info

def mark_room_read(room_id, user_id, last_message_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Check if record exists
        cursor.execute('SELECT id FROM room_members WHERE room_id = ? AND user_id = ?', (room_id, user_id))
        if cursor.fetchone():
            cursor.execute('UPDATE room_members SET last_read_message_id = ? WHERE room_id = ? AND user_id = ?', 
                           (last_message_id, room_id, user_id))
        else:
            # Maybe public room visitor who is not a member?
            # Ideally they should join first. But for now we only track members.
            pass
        conn.commit()
        return True
    except Exception as e:
        print(f"Error marking read: {e}")
        return False
    finally:
        conn.close()

def is_user_banned(room_id, user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT 1 FROM room_bans WHERE room_id = ? AND user_id = ?', (room_id, user_id))
    banned = cursor.fetchone()
    conn.close()
    return bool(banned)

def kick_user(room_id, target_user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM room_members WHERE room_id = ? AND user_id = ?', (room_id, target_user_id))
    conn.commit()
    conn.close()

def ban_user(room_id, target_user_id, banned_by, reason=""):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('INSERT INTO room_bans (room_id, user_id, banned_by, reason) VALUES (?, ?, ?, ?)', 
                       (room_id, target_user_id, banned_by, reason))
        cursor.execute('DELETE FROM room_members WHERE room_id = ? AND user_id = ?', (room_id, target_user_id))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()

def unban_user(room_id, target_user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM room_bans WHERE room_id = ? AND user_id = ?', (room_id, target_user_id))
    conn.commit()
    conn.close()

def get_room_banned_users(room_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT u.id, u.username, rb.reason, rb.banned_at
        FROM room_bans rb
        JOIN users u ON rb.user_id = u.id
        WHERE rb.room_id = ?
    ''', (room_id,))
    users = cursor.fetchall()
    conn.close()
    return [dict(u) for u in users]

def mute_user(room_id, target_user_id, is_muted):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE room_members SET is_muted = ? WHERE room_id = ? AND user_id = ?', (is_muted, room_id, target_user_id))
    conn.commit()
    conn.close()

def promote_user(room_id, target_user_id, role):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE room_members SET role = ? WHERE room_id = ? AND user_id = ?', (role, room_id, target_user_id))
    conn.commit()
    conn.close()

def get_room_members_list(room_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT u.id, u.username, rm.role, rm.is_muted, rm.joined_at
        FROM room_members rm
        JOIN users u ON rm.user_id = u.id
        WHERE rm.room_id = ?
    ''', (room_id,))
    members = cursor.fetchall()
    conn.close()
    return [dict(m) for m in members]

def get_room_by_name(name):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM rooms WHERE name = ?', (name,))
    room = cursor.fetchone()
    conn.close()
    return room

def get_room_by_id(room_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM rooms WHERE id = ?', (room_id,))
    room = cursor.fetchone()
    conn.close()
    return room

# Message Management
def save_message(user_id, room_name, content, msg_type='text'):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT id FROM rooms WHERE name = ?', (room_name,))
    room = cursor.fetchone()
    if not room:
        conn.close()
        return None
    
    room_id = room['id']
        
    cursor.execute('INSERT INTO messages (room_id, user_id, content, msg_type) VALUES (?, ?, ?, ?)',
                   (room_id, user_id, content, msg_type))
    msg_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return msg_id

def get_room_messages(room_name, limit=50):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute(f'''
        SELECT * FROM (
            SELECT m.id, m.content, m.msg_type, m.created_at, u.username as sender
            FROM messages m
            JOIN rooms r ON m.room_id = r.id
            JOIN users u ON m.user_id = u.id
            WHERE r.name = ?
            ORDER BY m.created_at DESC, m.id DESC
            LIMIT ?
        ) ORDER BY created_at ASC, id ASC
    ''', (room_name, limit))
    
    messages = cursor.fetchall()
    conn.close()
    return [dict(m) for m in messages]

# Admin Management
def authenticate_admin(username, password):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM admins WHERE username = ?', (username,))
    admin = cursor.fetchone()
    conn.close()
    
    if admin and check_password_hash(admin['password_hash'], password):
        return admin
    return None

def get_all_users(page=1, per_page=20):
    conn = get_db_connection()
    cursor = conn.cursor()
    offset = (page - 1) * per_page
    cursor.execute('SELECT * FROM users ORDER BY created_at DESC LIMIT ? OFFSET ?', (per_page, offset))
    users = cursor.fetchall()
    conn.close()
    return [dict(u) for u in users]

def count_users():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM users')
    count = cursor.fetchone()[0]
    conn.close()
    return count

def delete_user_global(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Delete related data to maintain integrity
        cursor.execute('DELETE FROM room_members WHERE user_id = ?', (user_id,))
        cursor.execute('DELETE FROM room_bans WHERE user_id = ? OR banned_by = ?', (user_id, user_id))
        cursor.execute('DELETE FROM messages WHERE user_id = ?', (user_id,))
        cursor.execute('DELETE FROM users WHERE id = ?', (user_id,))
        conn.commit()
        return True
    except Exception as e:
        print(e)
        return False
    finally:
        conn.close()

def update_user_global(user_id, username=None, password=None, is_banned=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        fields = []
        values = []
        if username:
            fields.append("username = ?")
            values.append(username)
        if password:
            fields.append("password_hash = ?")
            values.append(generate_password_hash(password))
        if is_banned is not None:
            fields.append("is_banned = ?")
            values.append(1 if is_banned else 0)
            
        if not fields:
            return False
            
        values.append(user_id)
        sql = f"UPDATE users SET {', '.join(fields)} WHERE id = ?"
        cursor.execute(sql, tuple(values))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()

# Friend Management
def add_friend(user_id, friend_id):
    if user_id == friend_id:
        return False, "不能添加自己为好友"
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if friend exists
    cursor.execute('SELECT id FROM users WHERE id = ?', (friend_id,))
    if not cursor.fetchone():
        conn.close()
        return False, "用户不存在"
        
    try:
        # Check if relationship exists
        cursor.execute('SELECT id FROM friends WHERE (user_id = ? AND friend_id = ?) OR (user_id = ? AND friend_id = ?)', 
                       (user_id, friend_id, friend_id, user_id))
        if cursor.fetchone():
             conn.close()
             return False, "已经是好友了"

        cursor.execute('INSERT INTO friends (user_id, friend_id) VALUES (?, ?)', (user_id, friend_id))
        conn.commit()
        conn.close()
        return True, "添加好友成功"
    except Exception as e:
        conn.close()
        print(f"Error adding friend: {e}")
        return False, "Database error"

def get_friends(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    query = '''
        SELECT u.id, u.username
        FROM users u
        JOIN friends f ON (u.id = f.friend_id AND f.user_id = ?) OR (u.id = f.user_id AND f.friend_id = ?)
    '''
    
    cursor.execute(query, (user_id, user_id))
    friends = cursor.fetchall()
    conn.close()
    return [dict(f) for f in friends]

# Admin Room Management
def get_all_rooms_paginated(page, per_page):
    conn = get_db_connection()
    cursor = conn.cursor()
    offset = (page - 1) * per_page
    cursor.execute('''
        SELECT r.*, 
               (SELECT COUNT(*) FROM room_members rm WHERE rm.room_id = r.id) as member_count,
               (SELECT u.username FROM room_members rm JOIN users u ON rm.user_id = u.id WHERE rm.room_id = r.id AND rm.role = 'owner') as owner_name
        FROM rooms r
        ORDER BY r.created_at DESC
        LIMIT ? OFFSET ?
    ''', (per_page, offset))
    rooms = cursor.fetchall()
    conn.close()
    return rooms

def count_rooms():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM rooms')
    count = cursor.fetchone()[0]
    conn.close()
    return count

def delete_room_global(room_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM messages WHERE room_id = ?', (room_id,))
        cursor.execute('DELETE FROM room_members WHERE room_id = ?', (room_id,))
        cursor.execute('DELETE FROM room_bans WHERE room_id = ?', (room_id,))
        cursor.execute('DELETE FROM rooms WHERE id = ?', (room_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting room: {e}")
        return False
    finally:
        conn.close()

# Interface Management
def add_interface(name, command, url, token=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO api_interfaces (name, command, url, token) 
            VALUES (?, ?, ?, ?)
        ''', (name, command, url, token))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error adding interface: {e}")
        return False
    finally:
        conn.close()

def update_interface(interface_id, name, command, url, token=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE api_interfaces 
            SET name = ?, command = ?, url = ?, token = ?
            WHERE id = ?
        ''', (name, command, url, token, interface_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating interface: {e}")
        return False
    finally:
        conn.close()

def toggle_interface(interface_id, is_enabled):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('UPDATE api_interfaces SET is_enabled = ? WHERE id = ?', (1 if is_enabled else 0, interface_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error toggling interface: {e}")
        return False
    finally:
        conn.close()

def delete_interface(interface_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM api_interfaces WHERE id = ?', (interface_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting interface: {e}")
        return False
    finally:
        conn.close()

def get_interfaces_paginated(page, per_page):
    conn = get_db_connection()
    cursor = conn.cursor()
    offset = (page - 1) * per_page
    cursor.execute('SELECT * FROM api_interfaces ORDER BY created_at DESC LIMIT ? OFFSET ?', (per_page, offset))
    interfaces = cursor.fetchall()
    conn.close()
    return [dict(i) for i in interfaces]

def count_interfaces():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM api_interfaces')
    count = cursor.fetchone()[0]
    conn.close()
    return count

def get_interface_by_id(interface_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM api_interfaces WHERE id = ?', (interface_id,))
    interface = cursor.fetchone()
    conn.close()
    return dict(interface) if interface else None

# Menu Management
def get_all_menus():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM menus ORDER BY sort_order ASC')
    menus = cursor.fetchall()
    conn.close()
    return [dict(m) for m in menus]

def get_recent_joins(limit=5):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT rm.joined_at, u.username, r.name as room_name
        FROM room_members rm
        JOIN users u ON rm.user_id = u.id
        JOIN rooms r ON rm.room_id = r.id
        ORDER BY rm.joined_at DESC
        LIMIT ?
    """, (limit,))
    joins = cursor.fetchall()
    conn.close()
    return [dict(j) for j in joins]

def get_top_active_users(limit=5):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT u.username, COUNT(m.id) as message_count
        FROM messages m
        JOIN users u ON m.user_id = u.id
        GROUP BY u.id
        ORDER BY message_count DESC
        LIMIT ?
    """, (limit,))
    users = cursor.fetchall()
    conn.close()
    return [dict(u) for u in users]

def add_menu(name, url, icon, sort_order):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO menus (name, url, icon, sort_order) 
            VALUES (?, ?, ?, ?)
        ''', (name, url, icon, sort_order))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error adding menu: {e}")
        return False
    finally:
        conn.close()

def update_menu(menu_id, name, url, icon, sort_order):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE menus 
            SET name = ?, url = ?, icon = ?, sort_order = ?
            WHERE id = ?
        ''', (name, url, icon, sort_order, menu_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating menu: {e}")
        return False
    finally:
        conn.close()

def delete_menu(menu_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM menus WHERE id = ?', (menu_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting menu: {e}")
        return False
    finally:
        conn.close()

def get_menu_by_id(menu_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM menus WHERE id = ?', (menu_id,))
    menu = cursor.fetchone()
    conn.close()
    return dict(menu) if menu else None

# Role Management
def get_all_roles():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM roles ORDER BY created_at DESC')
    roles = cursor.fetchall()
    conn.close()
    return [dict(r) for r in roles]

def add_role(name, description):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO roles (name, description) 
            VALUES (?, ?)
        ''', (name, description))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error adding role: {e}")
        return False
    finally:
        conn.close()

def update_role(role_id, name, description):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE roles 
            SET name = ?, description = ?
            WHERE id = ?
        ''', (name, description, role_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating role: {e}")
        return False
    finally:
        conn.close()

def delete_role(role_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM roles WHERE id = ?', (role_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting role: {e}")
        return False
    finally:
        conn.close()

def get_role_by_id(role_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM roles WHERE id = ?', (role_id,))
    role = cursor.fetchone()
    conn.close()
    return dict(role) if role else None

def get_role_menus(role_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT menu_id FROM role_menus WHERE role_id = ?', (role_id,))
    menus = cursor.fetchall()
    conn.close()
    return [m['menu_id'] for m in menus]

def update_role_menus(role_id, menu_ids):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM role_menus WHERE role_id = ?', (role_id,))
        for menu_id in menu_ids:
            cursor.execute('INSERT INTO role_menus (role_id, menu_id) VALUES (?, ?)', (role_id, menu_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating role menus: {e}")
        return False
    finally:
        conn.close()

def get_interface_by_command(command):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM api_interfaces WHERE command = ? AND is_enabled = 1', (command,))
    interface = cursor.fetchone()
    conn.close()
    return dict(interface) if interface else None


# Admin Management

def get_all_admins():

    conn = get_db_connection()

    cursor = conn.cursor()

    cursor.execute('SELECT id, username, created_at FROM admins ORDER BY created_at DESC')

    admins = cursor.fetchall()

    

    # Enrich with roles

    admin_list = []

    for admin in admins:

        admin_dict = dict(admin)

        cursor.execute('''

            SELECT r.id, r.name 

            FROM roles r

            JOIN admin_roles ar ON r.id = ar.role_id

            WHERE ar.admin_id = ?

        ''', (admin['id'],))

        admin_dict['roles'] = [dict(r) for r in cursor.fetchall()]

        admin_list.append(admin_dict)

        

    conn.close()

    return admin_list



def add_admin(username, password, role_ids=None):

    conn = get_db_connection()

    cursor = conn.cursor()

    try:

        password_hash = generate_password_hash(password)

        cursor.execute('INSERT INTO admins (username, password_hash) VALUES (?, ?)', (username, password_hash))

        admin_id = cursor.lastrowid

        

        if role_ids:

            for role_id in role_ids:

                cursor.execute('INSERT INTO admin_roles (admin_id, role_id) VALUES (?, ?)', (admin_id, role_id))

                

        conn.commit()

        return True

    except Exception as e:

        print(f"Error adding admin: {e}")

        return False

    finally:

        conn.close()



def update_admin(admin_id, username, password=None, role_ids=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        if password:
            password_hash = generate_password_hash(password)
            cursor.execute('UPDATE admins SET username = ?, password_hash = ? WHERE id = ?', (username, password_hash, admin_id))
        else:
            cursor.execute('UPDATE admins SET username = ? WHERE id = ?', (username, admin_id))
            
        if role_ids is not None:
            cursor.execute('DELETE FROM admin_roles WHERE admin_id = ?', (admin_id,))
            for role_id in role_ids:
                cursor.execute('INSERT INTO admin_roles (admin_id, role_id) VALUES (?, ?)', (admin_id, role_id))
                
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating admin: {e}")
        return False
    finally:
        conn.close()

def delete_admin(admin_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Check if it is the default admin (RYDS) - prevent deletion
        cursor.execute('SELECT username FROM admins WHERE id = ?', (admin_id,))
        admin = cursor.fetchone()
        if admin and admin['username'] == 'RYDS':
             return False # Cannot delete default admin
             
        cursor.execute('DELETE FROM admins WHERE id = ?', (admin_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting admin: {e}")
        return False
    finally:
        conn.close()

def get_admin_by_id(admin_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM admins WHERE id = ?', (admin_id,))
    admin = cursor.fetchone()
    
    if admin:
        admin_dict = dict(admin)
        cursor.execute('SELECT role_id FROM admin_roles WHERE admin_id = ?', (admin_id,))
        admin_dict['role_ids'] = [r['role_id'] for r in cursor.fetchall()]
        conn.close()
        return admin_dict
        
    conn.close()
    return None

def get_admin_menus(admin_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if super admin
    cursor.execute('SELECT username FROM admins WHERE id = ?', (admin_id,))
    admin = cursor.fetchone()
    if admin and admin['username'] == 'RYDS':
        # Super admin gets all menus
        cursor.execute('SELECT * FROM menus ORDER BY sort_order ASC')
        menus = cursor.fetchall()
        conn.close()
        return [dict(m) for m in menus]
        
    # Get roles for admin
    cursor.execute('SELECT role_id FROM admin_roles WHERE admin_id = ?', (admin_id,))
    roles = cursor.fetchall()
    role_ids = [r['role_id'] for r in roles]
    
    if not role_ids:
        conn.close()
        return []
        
    # Get menus for roles
    placeholders = ','.join(['?'] * len(role_ids))
    query = f'''
        SELECT DISTINCT m.* 
        FROM menus m
        JOIN role_menus rm ON m.id = rm.menu_id
        WHERE rm.role_id IN ({placeholders})
        ORDER BY m.sort_order ASC
    '''
    cursor.execute(query, role_ids)
    menus = cursor.fetchall()
    conn.close()
    return [dict(m) for m in menus]

