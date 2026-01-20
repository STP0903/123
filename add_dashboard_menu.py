import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'database', 'dawachat.db')

def add_dashboard_menu():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Check if menu exists
    cursor.execute("SELECT id FROM menus WHERE name = '数字大屏'")
    existing = cursor.fetchone()
    
    if not existing:
        cursor.execute('''
            INSERT INTO menus (name, url, icon, sort_order) 
            VALUES (?, ?, ?, ?)
        ''', ('数字大屏', 'admin.dashboard_screen', 'layui-icon-chart-screen', 10))
        print("Menu '数字大屏' added successfully.")
    else:
        print("Menu '数字大屏' already exists.")
        
    conn.commit()
    conn.close()

if __name__ == '__main__':
    add_dashboard_menu()