from flask import render_template, request, redirect, url_for, session, flash, jsonify, Response, stream_with_context
from . import admin_bp
from database.db import (
    authenticate_admin, get_all_users, count_users, delete_user_global, update_user_global, get_user_by_id, 
    get_all_rooms_paginated, count_rooms, delete_room_global, 
    get_ws_servers_paginated, count_ws_servers, add_ws_server, delete_ws_server, 
    get_ai_models_paginated, count_ai_models, add_ai_model, update_ai_model, delete_ai_model, toggle_ai_model, increment_token_usage, get_ai_model_by_id,
    get_interfaces_paginated, count_interfaces, add_interface, update_interface, delete_interface, toggle_interface, get_interface_by_id,
    get_all_menus, add_menu, update_menu, delete_menu, get_menu_by_id,
    get_all_roles, add_role, update_role, delete_role, get_role_by_id, get_role_menus, update_role_menus,
    get_all_admins, add_admin, update_admin, delete_admin, get_admin_menus, get_admin_by_id,
    get_enabled_ai_model, get_db_connection,
    count_messages_today, get_messages_stats_last_7_days, get_active_rooms_today, get_recent_alerts, get_room_distribution, get_recent_joins, get_top_active_users
)
import math
import requests
import json
from functools import wraps

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'admin_id' not in session:
            return redirect(url_for('admin.login'))
        return f(*args, **kwargs)
    return decorated_function

@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        admin = authenticate_admin(username, password)
        if admin:
            session['admin_id'] = admin['id']
            session['admin_name'] = admin['username']
            return redirect(url_for('admin.user_list'))
        else:
            return render_template('admin/login.html', error="Invalid credentials")
    return render_template('admin/login.html')

@admin_bp.route('/logout')
def logout():
    session.pop('admin_id', None)
    session.pop('admin_name', None)
    return redirect(url_for('admin.login'))

@admin_bp.route('/')
@admin_required
def index():
    return redirect(url_for('admin.user_list'))

@admin_bp.route('/users')
@admin_required
def user_list():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    users = get_all_users(page, per_page)
    total_users = count_users()
    total_pages = math.ceil(total_users / per_page)
    
    return render_template('admin/user_list.html', users=users, page=page, total_pages=total_pages)

@admin_bp.route('/users/edit/<int:user_id>', methods=['GET', 'POST'])
@admin_required
def edit_user(user_id):
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        # is_banned checkbox
        is_banned = 1 if request.form.get('is_banned') == 'on' else 0
        
        # Only update password if provided
        if not password:
            password = None
            
        success = update_user_global(user_id, username, password, is_banned)
        if success:
             return jsonify({'success': True})
        else:
             return jsonify({'success': False, 'message': 'Update failed'})
    
    user = get_user_by_id(user_id)
    return render_template('admin/user_edit.html', user=user)

@admin_bp.route('/users/delete/<int:user_id>', methods=['POST'])
@admin_required
def delete_user(user_id):
    success = delete_user_global(user_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Delete failed'})

@admin_bp.route('/servers')
@admin_required
def server_list():
    page = request.args.get('page', 1, type=int)
    per_page = 12
    servers = get_ws_servers_paginated(page, per_page)
    total_servers = count_ws_servers()
    total_pages = math.ceil(total_servers / per_page)
    
    if request.args.get('ajax'):
        return jsonify({
            'success': True,
            'servers': servers,
            'page': page,
            'total_pages': total_pages
        })
    
    return render_template('admin/server_list.html', servers=servers, page=page, total_pages=total_pages)

@admin_bp.route('/servers/add', methods=['POST'])
@admin_required
def add_server():
    name = request.form.get('name')
    url = request.form.get('url')
    
    if not name or not url:
        return jsonify({'success': False, 'message': 'Missing fields'})
        
    success = add_ws_server(name, url)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to add server'})

@admin_bp.route('/servers/delete/<int:server_id>', methods=['POST'])
@admin_required
def delete_server(server_id):
    success = delete_ws_server(server_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Delete failed'})

@admin_bp.route('/servers/test', methods=['POST'])
@admin_required
def test_server():
    url = request.json.get('url')
    if not url:
        return jsonify({'success': False, 'message': 'Missing URL'})
        
    # Simple check if URL is valid structure
    if not url.startswith('ws://') and not url.startswith('wss://'):
         return jsonify({'success': False, 'message': 'Invalid URL scheme (must be ws:// or wss://)'})
         
    return jsonify({'success': True, 'message': 'Format valid (Server check not implemented)'})

# AI Model Routes
@admin_bp.route('/ai-models')
@admin_required
def ai_model_list():
    page = request.args.get('page', 1, type=int)
    per_page = 6
    models = get_ai_models_paginated(page, per_page)
    total_models = count_ai_models()
    total_pages = math.ceil(total_models / per_page)
    
    if request.args.get('ajax'):
        return jsonify({
            'success': True,
            'models': models,
            'page': page,
            'total_pages': total_pages
        })
        
    return render_template('admin/ai_model_list.html', models=models, page=page, total_pages=total_pages)

@admin_bp.route('/ai-models/add', methods=['POST'])
@admin_required
def add_ai_model_route():
    name = request.form.get('name')
    api_url = request.form.get('api_url')
    api_key = request.form.get('api_key')
    system_prompt = request.form.get('system_prompt')
    model_identifier = request.form.get('model_identifier', 'gpt-3.5-turbo')
    
    if not name or not api_url or not api_key:
        return jsonify({'success': False, 'message': 'Missing required fields'})
        
    success = add_ai_model(name, api_url, api_key, system_prompt, model_identifier)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to add model'})

@admin_bp.route('/ai-models/edit/<int:model_id>', methods=['POST'])
@admin_required
def edit_ai_model_route(model_id):
    name = request.form.get('name')
    api_url = request.form.get('api_url')
    api_key = request.form.get('api_key')
    system_prompt = request.form.get('system_prompt')
    model_identifier = request.form.get('model_identifier', 'gpt-3.5-turbo')
    
    success = update_ai_model(model_id, name, api_url, api_key, system_prompt, model_identifier)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to update model'})

@admin_bp.route('/ai-models/delete/<int:model_id>', methods=['POST'])
@admin_required
def delete_ai_model_route(model_id):
    success = delete_ai_model(model_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Delete failed'})

@admin_bp.route('/ai-models/toggle/<int:model_id>', methods=['POST'])
@admin_required
def toggle_ai_model_route(model_id):
    is_enabled = request.json.get('is_enabled')
    success = toggle_ai_model(model_id, is_enabled)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Toggle failed'})

@admin_bp.context_processor
def inject_menus():
    if 'admin_id' in session:
        return {'sidebar_menus': get_admin_menus(session['admin_id'])}
    return {'sidebar_menus': []}

# Menu Management Routes
@admin_bp.route('/menus')
@admin_required
def menu_list():
    menus = get_all_menus()
    return render_template('admin/menu_list.html', menus=menus)

@admin_bp.route('/menus/add', methods=['POST'])
@admin_required
def add_menu_route():
    name = request.form.get('name')
    url = request.form.get('url')
    icon = request.form.get('icon')
    sort_order = request.form.get('sort_order', 0, type=int)
    
    if not name or not url:
        return jsonify({'success': False, 'message': 'Missing required fields'})
        
    success = add_menu(name, url, icon, sort_order)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to add menu'})

@admin_bp.route('/menus/edit/<int:menu_id>', methods=['POST'])
@admin_required
def edit_menu_route(menu_id):
    name = request.form.get('name')
    url = request.form.get('url')
    icon = request.form.get('icon')
    sort_order = request.form.get('sort_order', 0, type=int)
    
    success = update_menu(menu_id, name, url, icon, sort_order)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to update menu'})

@admin_bp.route('/menus/delete/<int:menu_id>', methods=['POST'])
@admin_required
def delete_menu_route(menu_id):
    success = delete_menu(menu_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Delete failed'})

# Role Management Routes
@admin_bp.route('/roles')
@admin_required
def role_list():
    roles = get_all_roles()
    return render_template('admin/role_list.html', roles=roles)

@admin_bp.route('/roles/add', methods=['POST'])
@admin_required
def add_role_route():
    name = request.form.get('name')
    description = request.form.get('description')
    
    if not name:
        return jsonify({'success': False, 'message': 'Role name is required'})
        
    success = add_role(name, description)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to add role'})

@admin_bp.route('/roles/edit/<int:role_id>', methods=['POST'])
@admin_required
def edit_role_route(role_id):
    name = request.form.get('name')
    description = request.form.get('description')
    
    success = update_role(role_id, name, description)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to update role'})

@admin_bp.route('/roles/delete/<int:role_id>', methods=['POST'])
@admin_required
def delete_role_route(role_id):
    success = delete_role(role_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Delete failed'})

@admin_bp.route('/roles/assign_menus/<int:role_id>', methods=['GET', 'POST'])
@admin_required
def role_assign_menus(role_id):
    if request.method == 'POST':
        menu_ids = request.json.get('menu_ids', [])
        success = update_role_menus(role_id, menu_ids)
        if success:
            return jsonify({'success': True})
        return jsonify({'success': False, 'message': 'Update failed'})
        
    role = get_role_by_id(role_id)
    all_menus = get_all_menus()
    role_menu_ids = get_role_menus(role_id)
    
    return jsonify({
        'role': role,
        'all_menus': all_menus,
        'role_menu_ids': role_menu_ids
    })

@admin_bp.route('/ai-models/test', methods=['POST'])
@admin_required
def test_ai_model_route():
    api_url = request.json.get('api_url')
    api_key = request.json.get('api_key')
    model = request.json.get('model', 'gpt-3.5-turbo')
    
    if not api_url or not api_key:
        return jsonify({'success': False, 'message': 'Missing API URL or Key'})
        
    # Proxy the request to test
    try:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        data = {
            "model": model,
            "messages": [{"role": "user", "content": "Hello, this is a test."}],
            "max_tokens": 10
        }
        
        # Determine if it's OpenAI compatible format (usually /v1/chat/completions)
        # We'll just try to hit the URL provided. If the user provided base URL, we might need to append /chat/completions
        target_url = api_url
        if not target_url.endswith('/chat/completions'):
             target_url = target_url.rstrip('/') + '/chat/completions'
             
        response = requests.post(target_url, json=data, headers=headers, timeout=10)
        
        if response.status_code == 200:
            return jsonify({'success': True, 'message': 'Connection successful!'})
        else:
            return jsonify({'success': False, 'message': f'Error {response.status_code}: {response.text[:100]}'})
            
    except Exception as e:
        return jsonify({'success': False, 'message': f'Connection failed: {str(e)}'})

@admin_bp.route('/rooms')
@admin_required
def room_list():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    rooms = get_all_rooms_paginated(page, per_page)
    total_rooms = count_rooms()
    total_pages = math.ceil(total_rooms / per_page)
    
    return render_template('admin/room_list.html', rooms=rooms, page=page, total_pages=total_pages)

@admin_bp.route('/rooms/delete/<int:room_id>', methods=['POST'])
@admin_required
def delete_room(room_id):
    success = delete_room_global(room_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Delete failed'})

# Interface Management Routes
@admin_bp.route('/interfaces')
@admin_required
def interface_list():
    page = request.args.get('page', 1, type=int)
    per_page = 10
    interfaces = get_interfaces_paginated(page, per_page)
    total_interfaces = count_interfaces()
    total_pages = math.ceil(total_interfaces / per_page)
    
    if request.args.get('ajax'):
        return jsonify({
            'success': True,
            'interfaces': interfaces,
            'page': page,
            'total_pages': total_pages
        })
        
    return render_template('admin/interface_list.html', interfaces=interfaces, page=page, total_pages=total_pages)

@admin_bp.route('/interfaces/add', methods=['POST'])
@admin_required
def add_interface_route():
    name = request.form.get('name')
    command = request.form.get('command')
    url = request.form.get('url')
    token = request.form.get('token')
    
    if not name or not command or not url:
        return jsonify({'success': False, 'message': 'Missing required fields'})
        
    success = add_interface(name, command, url, token)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to add interface'})

@admin_bp.route('/interfaces/edit/<int:interface_id>', methods=['POST'])
@admin_required
def edit_interface_route(interface_id):
    name = request.form.get('name')
    command = request.form.get('command')
    url = request.form.get('url')
    token = request.form.get('token')
    
    success = update_interface(interface_id, name, command, url, token)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to update interface'})

@admin_bp.route('/interfaces/delete/<int:interface_id>', methods=['POST'])
@admin_required
def delete_interface_route(interface_id):
    success = delete_interface(interface_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Delete failed'})

@admin_bp.route('/interfaces/toggle/<int:interface_id>', methods=['POST'])
@admin_required
def toggle_interface_route(interface_id):
    is_enabled = request.json.get('is_enabled')
    success = toggle_interface(interface_id, is_enabled)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Toggle failed'})

# Admin Management Routes
@admin_bp.route('/admins')
@admin_required
def admin_list():
    admins = get_all_admins()
    roles = get_all_roles()
    return render_template('admin/admin_list.html', admins=admins, roles=roles)

@admin_bp.route('/admins/add', methods=['POST'])
@admin_required
def add_admin_route():
    username = request.form.get('username')
    password = request.form.get('password')
    role_ids = request.form.getlist('role_ids[]')
    
    if not username or not password:
        return jsonify({'success': False, 'message': 'Username and password are required'})
        
    success = add_admin(username, password, role_ids)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to add admin'})

@admin_bp.route('/admins/edit/<int:admin_id>', methods=['POST'])
@admin_required
def edit_admin_route(admin_id):
    username = request.form.get('username')
    password = request.form.get('password')
    role_ids = request.form.getlist('role_ids[]')
    
    if not password:
        password = None
        
    success = update_admin(admin_id, username, password, role_ids)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to update admin'})

@admin_bp.route('/admins/delete/<int:admin_id>', methods=['POST'])
@admin_required
def delete_admin_route(admin_id):
    success = delete_admin(admin_id)
    if success:
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to delete admin (cannot delete super admin)'})

# AI Analysis Routes

@admin_bp.route('/ai_analysis')
@admin_required
def ai_analysis():
    return render_template('admin/ai_analysis.html')

@admin_bp.route('/ai_analysis/chat', methods=['POST'])
@admin_required
def ai_analysis_chat():
    message = request.json.get('message')
    history = request.json.get('history', [])
    
    ai_model = get_enabled_ai_model()
    if not ai_model:
        return jsonify({'error': 'No enabled AI model found'})
        
    api_key = ai_model['api_key']
    base_url = ai_model['api_url'].rstrip('/')
    if base_url.endswith('/chat/completions'):
        base_url = base_url[:-17] 
    
    api_url = base_url
    model = ai_model.get('model_identifier', 'gpt-3.5-turbo')
    system_prompt = ai_model.get('system_prompt', '')
    
    tools = [
        {
            "type": "function",
            "function": {
                "name": "execute_sql",
                "description": "Execute a SQL query on the database. Tables: users (id, username, is_banned), messages (id, room_id, user_id, content, created_at), rooms (id, name, room_code), room_members (room_id, user_id, role, joined_at).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "sql": {
                            "type": "string",
                            "description": "The SQL query to execute. Must be a SELECT statement."
                        }
                    },
                    "required": ["sql"]
                }
            }
        }
    ]
    
    # Enhanced System Prompt
    full_system_prompt = f"""{system_prompt}

You are a database analyst assistant.
1. Use the 'execute_sql' tool to query data when needed.
2. ALWAYS verify your data before answering.
3. If the user asks for analysis, first query the data, then analyze it.
4. Output your final answer in Markdown format. Use tables for data representation.
5. If the query returns no data, inform the user clearly.
6. When querying 'users' or 'messages', limit results to 20 unless specified otherwise.

Database Schema:
{get_schema_ddl()}
"""

    messages = [{"role": "system", "content": full_system_prompt}]
    for msg in history:
        messages.append(msg)
    messages.append({"role": "user", "content": message})
    
    def generate_workflow_stream():
        try:
            # Status: Thinking
            yield f"event: status\ndata: {json.dumps({'message': 'Thinking...'})}\n\n"
            
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}"
            }
            
            payload = {
                "model": model,
                "messages": messages,
                "tools": tools,
                "stream": False
            }
            
            print(f"Sending AI request to {api_url}")
            response = requests.post(f"{api_url}/chat/completions", headers=headers, json=payload, timeout=60)
            
            if response.status_code != 200:
                yield f"data: {json.dumps({'error': f'AI Error: {response.text}'})}\n\n"
                return

            result = response.json()
            choice = result['choices'][0]
            message_data = choice['message']
            
            # Check for tool calls
            if message_data.get('tool_calls'):
                tool_call = message_data['tool_calls'][0]
                
                if tool_call['function']['name'] == 'execute_sql':
                    import json
                    try:
                        args = json.loads(tool_call['function']['arguments'])
                        sql = args['sql']
                        
                        # Status: Querying
                        yield f"event: status\ndata: {json.dumps({'message': f'Executing SQL: {sql}'})}\n\n"
                        print(f"Executing SQL: {sql}")
                        
                        db_result = execute_sql_safe(sql)
                        
                        # Status: Analyzing
                        yield f"event: status\ndata: {json.dumps({'message': 'Analyzing results...'})}\n\n"
                        
                    except Exception as e:
                        db_result = {"error": f"Tool execution failed: {str(e)}"}
                    
                    messages.append(message_data)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call['id'],
                        "content": json.dumps(db_result, default=str)
                    })
                    
                    # Second call (streaming)
                    payload['messages'] = messages
                    payload['stream'] = True
                    del payload['tools'] 
                    
                    # Status: Generating
                    yield f"event: status\ndata: {json.dumps({'message': 'Generating report...'})}\n\n"
                    
                    stream_resp = requests.post(f"{api_url}/chat/completions", headers=headers, json=payload, stream=True, timeout=60)
                    
                    if stream_resp.status_code != 200:
                         yield f"data: {json.dumps({'error': f'Stream Error: {stream_resp.text}'})}\n\n"
                         return

                    for line in stream_resp.iter_lines():
                        if line:
                            line = line.decode('utf-8')
                            if line.startswith('data:'):
                                if line.startswith('data: '):
                                    yield line + '\n\n'
                                else:
                                    yield 'data: ' + line[5:] + '\n\n'
            else:
                 # No tool call, just return text
                 content = message_data.get('content', '')
                 chunk = {
                    "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": None}]
                 }
                 yield f"data: {json.dumps(chunk)}\n\n"
                 yield "data: [DONE]\n\n"
                 
        except Exception as e:
            print(f"Workflow Error: {e}")
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return Response(stream_with_context(generate_workflow_stream()), content_type='text/event-stream')

def get_schema_ddl():
    return """
    -- Users table: Contains registered users
    CREATE TABLE users (
        id INTEGER PRIMARY KEY, 
        username TEXT, 
        is_banned BOOLEAN -- 1 for banned, 0 for active
    );
    
    -- Rooms table: Chat rooms
    CREATE TABLE rooms (
        id INTEGER PRIMARY KEY, 
        name TEXT, 
        room_code TEXT -- Unique code for joining
    );
    
    -- Room Members: Users in rooms
    CREATE TABLE room_members (
        room_id INTEGER, 
        user_id INTEGER, 
        role TEXT, -- 'owner', 'admin', 'member'
        joined_at TIMESTAMP
    );
    
    -- Messages: Chat history
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY, 
        room_id INTEGER, 
        user_id INTEGER, 
        content TEXT, 
        created_at TIMESTAMP
    );
    """

def execute_sql_safe(sql):
    if not sql.strip().lower().startswith('select'):
        return {"error": "Only SELECT statements are allowed"}
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(sql)
        columns = [description[0] for description in cursor.description]
        results = [dict(zip(columns, row)) for row in cursor.fetchall()]
        conn.close()
        return results
    except Exception as e:
        return {"error": str(e)}

def generate_stream(api_url, headers, payload):
    try:
        print("Starting stream response...")
        response = requests.post(f"{api_url}/chat/completions", headers=headers, json=payload, stream=True, timeout=60)
        
        if response.status_code != 200:
            error_msg = f"Stream API Error: {response.status_code} - {response.text}"
            print(error_msg)
            yield f"data: {json.dumps({'error': error_msg})}\\n\\n"
            return

        for line in response.iter_lines():
            if line:
                line = line.decode('utf-8')
                # print(f"Stream line: {line[:50]}...") # Debug log
                if line.startswith('data:'):
                    # Ensure there is a space after colon for standard compliance
                    if line.startswith('data: '):
                        yield line + '\n\n'
                    else:
                        yield 'data: ' + line[5:] + '\n\n'
    except Exception as e:
        print(f"Stream Error: {e}")
        yield f"data: {json.dumps({'error': str(e)})}\n\n"

def generate_text_stream(content):
    # Simulate OpenAI stream format for static content
    chunk = {
        "id": "chatcmpl-mock",
        "object": "chat.completion.chunk",
        "created": 1234567890,
        "model": "mock",
        "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": None}]
    }
    yield f"data: {json.dumps(chunk)}\n\n"
    
    done = {
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]
    }
    yield f"data: {json.dumps(done)}\n\n"
    yield "data: [DONE]\n\n"

@admin_bp.route('/dashboard_screen')
@admin_required
def dashboard_screen():
    return render_template('admin/digital_screen.html')

@admin_bp.route('/dashboard/data')
@admin_required
def dashboard_data():
    try:
        data = {
            'total_users': count_users(),
            'total_rooms': count_rooms(),
            'messages_today': count_messages_today(),
            'active_rooms_today': get_active_rooms_today(),
            'message_stats': get_messages_stats_last_7_days(),
            'room_distribution': get_room_distribution(),
            'recent_alerts': get_recent_alerts(10),
            'recent_joins': get_recent_joins(5),
            'top_users': get_top_active_users(5)
        }
        return jsonify(data)
    except Exception as e:
        print(f"Dashboard Data Error: {e}")
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/dashboard/ai_analysis', methods=['POST'])
@admin_required
def dashboard_ai_analysis():
    message = request.json.get('message')
    
    ai_model = get_enabled_ai_model()
    if not ai_model:
        return jsonify({'error': 'No enabled AI model found'})
        
    api_key = ai_model['api_key']
    base_url = ai_model['api_url'].rstrip('/')
    if base_url.endswith('/chat/completions'):
        base_url = base_url[:-17] 
    
    api_url = base_url
    model = ai_model.get('model_identifier', 'gpt-3.5-turbo')
    
    # Get current stats context
    try:
        stats_summary = {
            'active_rooms': get_active_rooms_today(),
            'messages_today': count_messages_today(),
            'alerts': get_recent_alerts(5)
        }
    except:
        stats_summary = "Unavailable"

    system_prompt = f"""You are a Digital Dashboard Monitor AI.
Your goal is to analyze system status, security alerts, and user activity.
Current Snapshot: {json.dumps(stats_summary, ensure_ascii=False)}

1. Analyze alerts strictly.
2. If asked about trends, use SQL tools to query 'messages' table.
3. Keep responses concise and professional.
4. Use Markdown for formatting.
"""

    tools = [
        {
            "type": "function",
            "function": {
                "name": "execute_sql",
                "description": "Execute a SQL query. Tables: users, rooms, messages, room_members.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "sql": {"type": "string", "description": "SELECT statement"}
                    },
                    "required": ["sql"]
                }
            }
        }
    ]

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": message}
    ]

    def generate_dashboard_stream():
        try:
            yield f"event: status\ndata: {json.dumps({'message': 'Analyzing system data...'})}\n\n"
            
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}"
            }
            
            payload = {
                "model": model,
                "messages": messages,
                "tools": tools,
                "stream": False
            }
            
            response = requests.post(f"{api_url}/chat/completions", headers=headers, json=payload, timeout=60)
            
            if response.status_code != 200:
                yield f"data: {json.dumps({'error': f'AI Error: {response.text}'})}\n\n"
                return

            result = response.json()
            choice = result['choices'][0]
            message_data = choice['message']
            
            if message_data.get('tool_calls'):
                tool_call = message_data['tool_calls'][0]
                if tool_call['function']['name'] == 'execute_sql':
                    try:
                        args = json.loads(tool_call['function']['arguments'])
                        sql = args['sql']
                        yield f"event: status\ndata: {json.dumps({'message': f'Querying: {sql}'})}\n\n"
                        
                        db_result = execute_sql_safe(sql)
                        yield f"event: status\ndata: {json.dumps({'message': 'Analyzing results...'})}\n\n"
                        
                        messages.append(message_data)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call['id'],
                            "content": json.dumps(db_result, default=str)
                        })
                        
                        payload['messages'] = messages
                        payload['stream'] = True
                        del payload['tools'] 
                        
                        for chunk in generate_stream(api_url, headers, payload):
                            yield chunk
                            
                    except Exception as e:
                        yield f"data: {json.dumps({'error': f'Tool Error: {str(e)}'})}\n\n"
            else:
                content = message_data.get('content', '')
                for chunk in generate_text_stream(content):
                    yield chunk
                
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return Response(stream_with_context(generate_dashboard_stream()), content_type='text/event-stream')


