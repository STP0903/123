import os
from flask import Flask, render_template, request, session, redirect, url_for, jsonify
from flask_sock import Sock
import json
import secrets
import mimetypes
from datetime import datetime
from werkzeug.utils import secure_filename
from collections import defaultdict
from database.db import init_db, register_user, authenticate_user, save_message, get_room_messages, get_user_by_id, get_user_by_username, get_user_rooms, create_room, join_room, get_room_by_name, get_room_members_list, kick_user, ban_user, mute_user, promote_user, get_room_member_info, is_user_banned, add_friend, get_friends, mark_room_read, unban_user, get_room_banned_users, get_all_ws_servers, get_or_create_bot_user, get_enabled_ai_model, increment_token_usage, get_interface_by_command
import requests

# Set the template and static folders explicitly to absolute paths to avoid confusion
base_dir = os.path.dirname(os.path.abspath(__file__))
template_dir = os.path.join(base_dir, 'templates')
static_dir = os.path.join(base_dir, 'static')
upload_dir = os.path.join(static_dir, 'uploads')

if not os.path.exists(upload_dir):
    os.makedirs(upload_dir)

# Ensure Flask knows where to look for static files
app = Flask(__name__, template_folder=template_dir, static_folder=static_dir, static_url_path='/static')
app.config['UPLOAD_FOLDER'] = upload_dir

# Ensure correct MIME types for static assets
mimetypes.add_type('text/css', '.css')
mimetypes.add_type('application/javascript', '.js')
mimetypes.add_type('image/svg+xml', '.svg')
mimetypes.add_type('video/mp4', '.mp4')
mimetypes.add_type('application/pdf', '.pdf')

app.config['SECRET_KEY'] = 'development_secret_key_fixed'
sock = Sock(app)

# Register Admin Blueprint
from admin import admin_bp
app.register_blueprint(admin_bp)

print(f"App initialized. Root path: {app.root_path}")

# Normalize Content-Type headers for static responses
@app.after_request
def ensure_static_mime(response):
    try:
        path = request.path
        if path.startswith(app.static_url_path):
            if path.endswith('.css'):
                response.headers['Content-Type'] = 'text/css; charset=utf-8'
            elif path.endswith('.js'):
                response.headers['Content-Type'] = 'application/javascript; charset=utf-8'
            elif path.endswith('.svg'):
                response.headers['Content-Type'] = 'image/svg+xml'
            elif path.endswith('.mp4'):
                response.headers['Content-Type'] = 'video/mp4'
            elif path.endswith('.pdf'):
                response.headers['Content-Type'] = 'application/pdf'
    except Exception:
        pass
    return response

import re

# In-memory storage for active connections (still needed for broadcasting)
# Structure: {room_id: [ws_connection, ...]}
rooms = {}

# Global map to track active user connections for single-session enforcement
# Structure: {user_id: ws_connection}
connected_user_sockets = {}

# Online users cache: { room_name: set(nickname) }
online_users = defaultdict(set)

def broadcast_users_payload(room_id):
    return json.dumps({'type':'users','users':sorted(list(online_users.get(room_id,set())))})

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('chat'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        nickname = request.form.get('nickname')
        password = request.form.get('password')
        ws_server_url = request.form.get('ws_server_url')
        
        user = get_user_by_username(nickname)
        if not user:
             servers = get_all_ws_servers()
             return render_template('login.html', error="该用户名不存在", servers=servers)

        authenticated_user = authenticate_user(nickname, password)
        if authenticated_user:
            session['user_id'] = authenticated_user['id']
            session['nickname'] = authenticated_user['username']
            if ws_server_url:
                session['ws_server_url'] = ws_server_url
            # Default to public room
            session['current_room'] = '如屿得水猫猫队'
            return redirect(url_for('chat'))
        else:
            servers = get_all_ws_servers()
            return render_template('login.html', error="密码错误", servers=servers)
            
    servers = get_all_ws_servers()
    return render_template('login.html', servers=servers)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        nickname = request.form.get('nickname')
        password = request.form.get('password')
        
        # Validation
        if not nickname or not password:
             return render_template('register.html', error="请输入用户名和密码")
        
        if len(nickname) < 2 or len(nickname) > 20:
             return render_template('register.html', error="用户名长度需在2-20个字符之间")
             
        if not re.match(r'^[\w\u4e00-\u9fa5]+$', nickname):
             return render_template('register.html', error="用户名只能包含字母、数字、下划线或中文")

        if len(password) < 6:
             return render_template('register.html', error="密码长度至少需要6位")

        if nickname and password:
            user_id = register_user(nickname, password)
            if user_id:
                # Auto login
                session['user_id'] = user_id
                session['nickname'] = nickname
                session['current_room'] = '如屿得水猫猫队'
                return redirect(url_for('chat'))
            else:
                return render_template('register.html', error="该用户名已被注册")
    return render_template('register.html')

@app.route('/chat')
def chat():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    current_room = session.get('current_room', '如屿得水猫猫队')
    nickname = session.get('nickname')
    user_id = session.get('user_id')
    
    # Load user rooms (sorted by activity)
    user_rooms = get_user_rooms(user_id)
    
    # Get current room details for UI (e.g. room_code)
    room_info = get_room_by_name(current_room)
    
    # Get user role and read status in current room
    user_role = 'member'
    last_read_message_id = 0
    unread_count = 0
    
    if room_info:
        member_info = get_room_member_info(room_info['id'], user_id)
        if member_info:
            user_role = member_info['role']
            last_read_message_id = member_info['last_read_message_id'] or 0
            
        # Find unread count for current room from user_rooms
        for r in user_rooms:
            if r['id'] == room_info['id']:
                unread_count = r['unread_count']
                break
    
    # Load history for current room
    # Fetch enough messages to show unread ones
    limit = max(10, unread_count + 5)
    messages = get_room_messages(current_room, limit=limit)
    
    ws_server_url = session.get('ws_server_url')

    return render_template('index.html', 
                           nickname=nickname, 
                           current_room=current_room, 
                           messages=messages,
                           rooms=user_rooms,
                           room_info=room_info,
                           user_role=user_role,
                           user_id=user_id,
                           last_read_message_id=last_read_message_id,
                           ws_server_url=ws_server_url)

@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'No file part'}), 400
        
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'No selected file'}), 400
        
    if file:
        filename = secure_filename(file.filename)
        # Generate unique filename to avoid overwrite
        unique_filename = f"{secrets.token_hex(8)}_{filename}"
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], unique_filename))
        
        file_url = url_for('static', filename=f'uploads/{unique_filename}')
        
        # Determine simple type
        mime_type = mimetypes.guess_type(filename)[0]
        msg_type = 'file'
        if mime_type and mime_type.startswith('image'):
            msg_type = 'image'
        elif mime_type and mime_type.startswith('video'):
            msg_type = 'video'
            
        return jsonify({'success': True, 'url': file_url, 'type': msg_type})

@app.route('/api/room/<int:room_id>/mark_read', methods=['POST'])
def api_mark_room_read(room_id):
    try:
        if 'user_id' not in session:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 401
        
        data = request.json
        if not data:
             return jsonify({'success': False, 'message': 'Invalid JSON'}), 400

        last_message_id = data.get('last_message_id')
        
        if last_message_id is None:
             return jsonify({'success': False, 'message': 'Missing last_message_id'}), 400
             
        success = mark_room_read(room_id, session['user_id'], last_message_id)
        return jsonify({'success': success})
    except Exception as e:
        print(f"Error in api_mark_room_read: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/room/<int:room_id>/management_info')
def api_room_management_info(room_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    user_id = session['user_id']
    
    # Check permission
    member_info = get_room_member_info(room_id, user_id)
    if not member_info or member_info['role'] not in ['owner', 'admin']:
        return jsonify({'success': False, 'message': 'Permission denied'}), 403
        
    members = get_room_members_list(room_id)
    banned_users = get_room_banned_users(room_id)
    
    return jsonify({
        'success': True,
        'members': members,
        'banned_users': banned_users,
        'current_user_role': member_info['role']
    })

@app.route('/api/room/<int:room_id>/members')
def api_room_members_public(room_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    # Allow any logged in user to see members of the room they are in
    # Or just anyone? Let's check if they are a member.
    # For simplicity, if they can access the room page, they can see members.
    # But strictly speaking, we might want to check membership.
    # member_info = get_room_member_info(room_id, session['user_id'])
    # if not member_info:
    #      return jsonify({'success': False, 'message': 'Not a member'}), 403

    members = get_room_members_list(room_id)
    # We might want to filter sensitive info if any, but username/role/is_muted is fine.
    return jsonify({'success': True, 'members': members})

@app.route('/api/room/<int:room_id>/unban', methods=['POST'])
def api_unban_user(room_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
        
    user_id = session['user_id']
    data = request.json
    target_user_id = data.get('target_user_id')
    
    if not target_user_id:
        return jsonify({'success': False, 'message': 'Target user ID required'}), 400
        
    # Check permission
    member_info = get_room_member_info(room_id, user_id)
    if not member_info or member_info['role'] not in ['owner', 'admin']:
        return jsonify({'success': False, 'message': 'Permission denied'}), 403
        
    unban_user(room_id, target_user_id)
    
    return jsonify({'success': True, 'message': 'User unbanned'})

@app.route('/api/user_rooms')
def api_user_rooms():
    if 'user_id' not in session:
        return jsonify([]), 401
    user_rooms = get_user_rooms(session['user_id'])
    return jsonify(user_rooms)

@app.route('/room/create', methods=['POST'])
def create_new_room():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    data = request.json
    room_name = data.get('name')
    if not room_name:
        return jsonify({'success': False, 'message': 'Room name required'}), 400
        
    room_id = create_room(room_name, owner_id=session['user_id'])
    if room_id:
        return jsonify({'success': True, 'room_name': room_name})
    else:
        return jsonify({'success': False, 'message': 'Room name already exists'}), 400

@app.route('/room/join', methods=['POST'])
def join_existing_room():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    data = request.json
    room_name = data.get('room_name')
    if not room_name:
         return jsonify({'success': False, 'message': 'Room name or code required'}), 400
    
    # Check if input matches room code format (6 digits)
    import re
    room_code = None
    if re.match(r'^\d{6}$', room_name):
        room_code = room_name
        room_name = None # Clear name to prioritize code lookup
    
    success, message = join_room(session['user_id'], room_name=room_name, room_code=room_code)
    if success:
        # If joined by code, we need to redirect to the room name
        if room_code:
            # We need to find the room name for the redirect
            # Re-fetch room info
            from database.db import get_room_by_id, get_db_connection
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute('SELECT name FROM rooms WHERE room_code = ?', (room_code,))
            res = cur.fetchone()
            conn.close()
            if res:
                return jsonify({'success': True, 'redirect_to': res['name']})
            else:
                return jsonify({'success': True}) # Should not happen if join success
        return jsonify({'success': True})
    else:
        return jsonify({'success': False, 'message': message}), 404

@app.route('/friend/add', methods=['POST'])
def add_new_friend():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    data = request.json
    friend_id = data.get('friend_id')
    
    if not friend_id:
        return jsonify({'success': False, 'message': 'Friend ID required'}), 400
        
    try:
        friend_id = int(friend_id)
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid Friend ID'}), 400
        
    success, message = add_friend(session['user_id'], friend_id)
    if success:
        return jsonify({'success': True, 'message': message})
    else:
        return jsonify({'success': False, 'message': message}), 400

@app.route('/api/friends')
def get_user_friends():
    if 'user_id' not in session:
        return jsonify([]), 401
    friends = get_friends(session['user_id'])
    return jsonify(friends)


@app.route('/api/room/switch', methods=['POST'])
def api_switch_room():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    data = request.json
    room_name = data.get('room_name')
    if not room_name:
        return jsonify({'success': False, 'message': 'Room name required'}), 400
        
    room = get_room_by_name(room_name)
    if not room:
        return jsonify({'success': False, 'message': 'Room not found'}), 404
        
    # Join room to ensure membership
    join_room(session['user_id'], room_name)
    session['current_room'] = room_name
    
    # Get room details for UI
    room_info = get_room_by_name(room_name)
    
    # Get user role
    user_role = 'member'
    member_info = get_room_member_info(room['id'], session['user_id'])
    if member_info:
        user_role = member_info['role']
        
    return jsonify({
        'success': True, 
        'room_name': room_name,
        'room_id': room['id'],
        'room_code': room['room_code'],
        'user_role': user_role
    })

@app.route('/api/room/<room_name>/messages')
def api_room_messages(room_name):
    if 'user_id' not in session:
        return jsonify({'success': False}), 401
        
    limit = request.args.get('limit', 50, type=int)
    messages = get_room_messages(room_name, limit=limit)
    return jsonify({'success': True, 'messages': messages})

@app.route('/room/<path:room_name>')
def switch_room(room_name):
    # If user tries to switch to a room, check if they are member or if it's public.
    # For now, simply update session. The sidebar list logic handles visibility.
    # If they are not member, they might want to join?
    # Let's auto-join if they visit the link?
    # Or just switch context.
    
    # Check if room exists
    room = get_room_by_name(room_name)
    if not room:
        return redirect(url_for('chat'))

    # If it's not the public room, try to join it (if not already)
    # Actually, always join to ensure room_members list is up to date for broadcasting
    join_room(session['user_id'], room_name)

    session['current_room'] = room_name
    return redirect(url_for('chat'))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@sock.route('/ws')
def echo(ws):
    user_id = session.get('user_id')
    nickname = session.get('nickname')
    current_room = session.get('current_room', '如屿得水猫猫队')
    
    if not user_id:
        ws.close()
        return

    # Security check: Verify user exists in DB
    user = get_user_by_id(user_id)
    if not user:
        # Invalid user_id or user deleted
        ws.close()
        return
    
    # Use nickname from DB to be safe
    nickname = user['username']

    # Single session enforcement
    if user_id in connected_user_sockets:
        old_ws = connected_user_sockets[user_id]
        try:
            # Send system message to old socket
            old_ws.send(json.dumps({
                'type': 'system', 
                'message': '您的账号在其他设备登录，您已被强制下线。',
                'action': 'force_logout'
            }))
            # We don't close it immediately here to let the message go through, 
            # or we rely on the client to close upon receiving 'force_logout'.
            # But robust server should close it.
            # Due to Flask-Sock synchronous nature, closing might need to be careful.
            # However, since each ws is a separate thread/greenlet, closing it from here *might* work if it's thread-safe.
            # Flask-Sock wraps simple-websocket.
            # A safer way is to just let the client handle it, but we overwrite the map entry.
            # If we don't close, the old loop continues.
            # Let's try to close it.
            try:
                old_ws.close()
            except:
                pass
        except:
            pass
    
    # Register new connection
    connected_user_sockets[user_id] = ws

    # Check if banned
    room_obj = get_room_by_name(current_room)
    if room_obj and is_user_banned(room_obj['id'], user_id):
         ws.send(json.dumps({'type': 'system', 'message': '您已被此房间封禁。', 'action': 'force_logout'}))
         ws.close()
         return

    if current_room not in rooms:
        rooms[current_room] = []
    rooms[current_room].append(ws)

    online_users[current_room].add(nickname)
    
    try:
        # Send online users list
        ws.send(broadcast_users_payload(current_room))
    except Exception:
        pass

    broadcast(current_room, {'type': 'system', 'message': f'{nickname} 加入了聊天室。'})
    
    try:
        while True:
            data = ws.receive()
            if not data:
                break
            try:
                message_data = json.loads(data)
            except json.JSONDecodeError:
                continue
            
            msg_type = message_data.get('type', 'message')
            
            # Handle Moderation Commands
            if msg_type in ['kick', 'ban', 'mute', 'promote']:
                target_user_id = message_data.get('target_user_id')
                target_username = message_data.get('target_username')
                
                # Resolve username to ID if needed
                if not target_user_id and target_username:
                    u = get_user_by_username(target_username)
                    if u:
                        target_user_id = u['id']
                
                if not target_user_id:
                     continue

                # Verify permissions
                if not room_obj:
                     continue
                
                requester_info = get_room_member_info(room_obj['id'], user_id)
                if not requester_info or requester_info['role'] not in ['owner', 'admin']:
                    ws.send(json.dumps({'type': 'system', 'message': '权限不足'}))
                    continue
                
                target_info = get_room_member_info(room_obj['id'], target_user_id)
                if not target_info:
                    continue
                    
                # Owners cannot be targeted
                if target_info['role'] == 'owner':
                     ws.send(json.dumps({'type': 'system', 'message': '无法对房主执行操作'}))
                     continue

                # Execute Action
                if msg_type == 'kick':
                    kick_user(room_obj['id'], target_user_id)
                    broadcast(current_room, {'type': 'system', 'message': f'用户 {target_user_id} 被移出房间'})
                    # Force remove if online
                    if target_user_id in connected_user_sockets:
                        try:
                            connected_user_sockets[target_user_id].send(json.dumps({'type': 'system', 'message': '您已被移出房间', 'action': 'room_kicked'}))
                        except:
                            pass
                            
                elif msg_type == 'ban':
                    ban_user(room_obj['id'], target_user_id, user_id, reason="Banned by admin")
                    broadcast(current_room, {'type': 'system', 'message': f'用户 {target_user_id} 被封禁'})
                    if target_user_id in connected_user_sockets:
                        try:
                            connected_user_sockets[target_user_id].send(json.dumps({'type': 'system', 'message': '您已被封禁', 'action': 'room_kicked'}))
                        except:
                            pass
                            
                elif msg_type == 'mute':
                    new_mute_status = message_data.get('is_muted', 1)
                    mute_user(room_obj['id'], target_user_id, new_mute_status)
                    action_str = "禁言" if new_mute_status else "解除禁言"
                    broadcast(current_room, {'type': 'system', 'message': f'用户 {target_user_id} 已被{action_str}'})
                    
                elif msg_type == 'promote':
                    new_role = message_data.get('role', 'member')
                    promote_user(room_obj['id'], target_user_id, new_role)
                    broadcast(current_room, {'type': 'system', 'message': f'用户 {target_user_id} 身份变更为 {new_role}'})
                
                # Refresh user list for everyone
                # Re-broadcasting user list might be complex as we need to update roles in the list too.
                # For now, let's just let the actions take effect.
                continue

            content = message_data.get('content', '')
            if not content:
                continue
                
            # Check mute status
            if room_obj:
                sender_info = get_room_member_info(room_obj['id'], user_id)
                if sender_info and sender_info['is_muted']:
                    ws.send(json.dumps({'type': 'system', 'message': '您已被禁言，无法发送消息。'}))
                    continue

            # Save to DB
            # Use 'text' if type is 'message' to be consistent with DB default
            db_msg_type = 'text' if msg_type == 'message' else msg_type
            saved_msg_id = save_message(user_id, current_room, content, msg_type=db_msg_type)
            if not saved_msg_id:
                # Room might not exist or other error
                continue
            
            # Broadcast Message
            # Frontend expects 'type': 'user' for user messages
            msg_to_send = {
                'type': 'user',
                'id': saved_msg_id,
                'msg_type': db_msg_type, 
                'sender': nickname,
                'content': content,
                'created_at': 'Just now' # Or formatted time
            }
            broadcast(current_room, msg_to_send)
            
            # Broadcast Room List Update to all members of this room
            # This ensures auto-sorting
            if room_obj:
                members = get_room_members_list(room_obj['id'])
                for member in members:
                    m_uid = member['id']
                    if m_uid in connected_user_sockets:
                        try:
                            connected_user_sockets[m_uid].send(json.dumps({
                                'type': 'room_list_update',
                                'room_id': room_obj['id']
                            }))
                        except:
                            pass
            
            # Bot Handler
            if content.startswith('@'):
                bot_user = get_or_create_bot_user()
                if bot_user:
                    bot_response_content = None
                    bot_msg_type = 'text'
                    
                    if content.startswith('@内小妹') or content.startswith('@内小师'):
                        prompt = content.replace('@内小妹', '', 1).replace('@内小师', '', 1).strip()
                        if not prompt:
                             bot_response_content = "有什么可以帮你的吗？"
                        else:
                             # AI Logic
                             model = get_enabled_ai_model()
                             if model:
                                 try:
                                     headers = {
                                         "Authorization": f"Bearer {model['api_key']}",
                                         "Content-Type": "application/json"
                                     }
                                     messages = []
                                     if model['system_prompt']:
                                         messages.append({"role": "system", "content": model['system_prompt']})
                                     messages.append({"role": "user", "content": prompt})
                                     
                                     payload = {
                                         "model": model.get('model_identifier', 'gpt-3.5-turbo'),
                                         "messages": messages
                                     }
                                     
                                      # Pre-process URL if it clearly looks like a base URL
                                     api_url = model['api_url']
                                     if api_url.endswith('/v1') or api_url.endswith('/v1/'):
                                         api_url = api_url.rstrip('/') + '/chat/completions'

                                     response = requests.post(api_url, json=payload, headers=headers, timeout=30)
                                     
                                     # Retry logic for common URL issues if not already fixed
                                     if response.status_code in [404, 405, 307, 308] and not api_url.endswith('/chat/completions'):
                                         new_url = api_url.rstrip('/') + '/chat/completions'
                                         response = requests.post(new_url, json=payload, headers=headers, timeout=30)
                                         
                                     if response.status_code == 200:
                                         data = response.json()
                                         bot_response_content = data['choices'][0]['message']['content']
                                         usage = data.get('usage', {})
                                         total_tokens = usage.get('total_tokens', 0)
                                         increment_token_usage(model['id'], total_tokens)
                                     else:
                                         # Try to get error message from JSON
                                         try:
                                             err_data = response.json()
                                             err_msg = err_data.get('error', {}).get('message', response.text)
                                         except:
                                             err_msg = response.text
                                             
                                         bot_response_content = f"AI 服务出错了 ({response.status_code}): {err_msg}"
                                 except Exception as e:
                                     bot_response_content = f"AI 连接失败: {str(e)}"
                             else:
                                 bot_response_content = "管理员还没有配置或启用 AI 模型哦。"

                    elif content.startswith('@天气'):
                        city = content.replace('@天气', '', 1).strip()
                        if not city:
                            # Auto-detect location via IP API
                            try:
                                # Using ip-api.com which is free and returns JSON
                                # If no IP is provided, it uses the requester's IP (the server's IP in this case)
                                resp = requests.get('http://ip-api.com/json/?lang=zh-CN', timeout=5)
                                if resp.status_code == 200:
                                    data = resp.json()
                                    if data.get('status') == 'success':
                                        city = data.get('city') or data.get('regionName') or "北京"
                                    else:
                                        city = "北京"
                                else:
                                    city = "北京"
                            except:
                                city = "北京" # Fallback
                        
                        try:
                            # 1. Geocoding using Open-Meteo
                            geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1&language=zh&format=json"
                            geo_resp = requests.get(geo_url, timeout=5)
                            geo_data = geo_resp.json()
                            
                            if not geo_data.get('results'):
                                raise Exception("City not found")
                                
                            lat = geo_data['results'][0]['latitude']
                            lon = geo_data['results'][0]['longitude']
                            real_city_name = geo_data['results'][0]['name']
                            
                            # 2. Weather Data using Open-Meteo
                            weather_url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true&timezone=auto"
                            w_resp = requests.get(weather_url, timeout=5)
                            w_data = w_resp.json()
                            
                            current_weather = w_data['current_weather']
                            temp_val = current_weather['temperature']
                            w_code = current_weather['weathercode']
                            
                            # Map WMO codes to our states
                            state = 'sunny'
                            weather_desc = "晴"
                            
                            if w_code == 0:
                                state = 'sunny'
                                weather_desc = "晴朗"
                            elif w_code in [1, 2, 3]:
                                state = 'cloudy'
                                weather_desc = "多云"
                            elif w_code in [45, 48]:
                                state = 'cloudy'
                                weather_desc = "有雾"
                            elif w_code in [51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99]:
                                state = 'rainy'
                                weather_desc = "有雨"
                            elif w_code in [71, 73, 75, 77, 85, 86]:
                                state = 'snowy'
                                weather_desc = "有雪"
                                
                            temp = f"{temp_val}°C"
                            desc = f"{real_city_name}当前气温 {temp}，{weather_desc}"
                            now = datetime.now().strftime('%Y-%m-%d %H:%M')

                        except Exception as e:
                            print(f"Weather API Error: {e}")
                            # Mock Weather Data Fallback
                            weather_states = ['sunny', 'rainy', 'cloudy', 'snowy']
                            import random
                            state = random.choice(weather_states)
                            temp = f"{random.randint(-5, 35)}°C"
                            desc = f"{city} (无法获取实时数据，随机生成) 气温 {temp}"
                            now = datetime.now().strftime('%Y-%m-%d %H:%M')
                        
                        weather_data = {
                            'city': city,
                            'temp': temp,
                            'state': state,
                            'desc': desc,
                            'time': now
                        }
                        bot_response_content = json.dumps(weather_data)
                        bot_msg_type = 'weather'

                    elif content.startswith('@音乐一下'):
                        # Mock Music Data
                        music_list = [
                            {'title': 'Chill Vibes', 'url': 'https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3'},
                            {'title': 'Upbeat Tune', 'url': 'https://www.soundhelix.com/examples/mp3/SoundHelix-Song-2.mp3'},
                             {'title': 'Relaxing Piano', 'url': 'https://www.soundhelix.com/examples/mp3/SoundHelix-Song-3.mp3'}
                        ]
                        import random
                        music = random.choice(music_list)
                        bot_response_content = json.dumps(music)
                        bot_msg_type = 'music'

                    # elif content.startswith('@新闻'):
                    #      # Mock News Data
                    #      news_list = [
                    #          {'title': '科技圈大事件：AI 模型突破新高度', 'link': '#'},
                    #          {'title': '今日天气：全国多地迎来降温', 'link': '#'},
                    #          {'title': '体育快讯：主要赛事比分一览', 'link': '#'},
                    #          {'title': '健康生活：保持充足睡眠的重要性', 'link': '#'}
                    #      ]
                    #      bot_response_content = json.dumps(news_list)
                    #      bot_msg_type = 'news'
                    
                    # Generic Interface Handler
                    else:
                        # Extract command (e.g. @Music from "@Music song name")
                        content_stripped = content.strip()
                        parts = content_stripped.split(' ', 1)
                        command = parts[0]
                        interface_arg = parts[1].strip() if len(parts) > 1 else ''
                        
                        print(f"DEBUG: Processing command: '{command}', Arg: '{interface_arg}'")
                        
                        interface = get_interface_by_command(command)
                        if interface:
                            print(f"DEBUG: Found interface: {interface['name']} (ID: {interface['id']})")
                            # Special handling for Movie interface (iframe embedding)
                            if '电影' in command or 'movie' in command.lower():
                                # For movie interface, we just concatenate the URL and return it for iframe embedding
                                # We do NOT make a backend request
                                movie_url = interface['url'] + interface_arg
                                bot_response_content = movie_url
                                bot_msg_type = 'movie'
                            else:
                                try:
                                    # Prepare payload
                                    payload = {}
                                    if interface['token']:
                                        payload['token'] = interface['token']
                                    
                                    # Use 'msg' as default parameter for argument, or 'name' if empty
                                    # Based on user request "implement @Music music", we assume the argument is passed.
                                    if interface_arg:
                                        payload['msg'] = interface_arg
                                        payload['name'] = interface_arg # Try both common params
                                        payload['text'] = interface_arg
                                    
                                    # Send Request
                                    # Assuming POST as per user demo
                                    resp = requests.post(interface['url'], data=payload, timeout=10)
                                    
                                    if resp.status_code == 200:
                                        try:
                                            result = resp.json()
                                            
                                            # Handle Music API Response specifically if it's the music interface
                                            if '音乐' in command or 'music' in command.lower():
                                                # Try to find music URL in response
                                                # Common formats: {data: {url: ...}}, {url: ...}, {mp3: ...}
                                                music_url = None
                                                title = interface_arg or "未知歌曲"
                                                cover = ""
                                                
                                                # Heuristic parsing for common music APIs
                                                if isinstance(result, dict):
                                                    data_obj = result.get('data')
                                                    
                                                    # Case 1: data is a list (Handle user's case)
                                                    if isinstance(data_obj, list) and len(data_obj) > 0:
                                                        item = data_obj[0]
                                                        music_url = item.get('url') or item.get('mp3') or item.get('src') or item.get('music_url')
                                                        title = item.get('song') or item.get('title') or item.get('name') or title
                                                        cover = item.get('pic') or item.get('cover') or item.get('picture') or ""
                                                        # Also try to get artist
                                                        author = item.get('sing') or item.get('singer') or item.get('artist') or ""
                                                        
                                                    # Case 2: data is a dict
                                                    elif isinstance(data_obj, dict):
                                                        music_url = data_obj.get('url') or data_obj.get('mp3') or data_obj.get('src')
                                                        title = data_obj.get('title') or data_obj.get('name') or title
                                                        cover = data_obj.get('cover') or data_obj.get('pic') or ""
                                                        author = data_obj.get('sing') or data_obj.get('singer') or data_obj.get('artist') or ""
                                                        
                                                    # Case 3: Flat structure
                                                    elif 'url' in result:
                                                        music_url = result['url']
                                                    elif 'mp3' in result:
                                                        music_url = result['mp3']
                                                
                                                if music_url:
                                                    music_data = {
                                                        'title': title,
                                                        'url': music_url,
                                                        'cover': cover,
                                                        'author': locals().get('author', '')
                                                    }
                                                    bot_response_content = json.dumps(music_data)
                                                    bot_msg_type = 'music'
                                                else:
                                                    bot_response_content = "未能找到相关歌曲。"
                                            elif '新闻' in command or 'news' in command.lower() or 'day' in command.lower():
                                                # Parse News Data
                                                news_items = []
                                                
                                                # Heuristic parsing for common news APIs
                                                if isinstance(result, dict):
                                                    data_obj = result.get('data')
                                                    
                                                    # Case 1: data is a list of news items
                                                    if isinstance(data_obj, list):
                                                        for item in data_obj[:10]: # Limit to 10 items
                                                            news_item = {
                                                                'title': item.get('title') or item.get('name') or "无标题",
                                                                'time': item.get('time') or item.get('date') or item.get('created_at') or "",
                                                                'hot': item.get('hot') or item.get('views') or "",
                                                                'url': item.get('url') or item.get('link') or "#"
                                                            }
                                                            news_items.append(news_item)
                                                            
                                                    # Case 2: data is a dict containing a list
                                                    elif isinstance(data_obj, dict):
                                                        # Try to find a list within the dict
                                                        for key, value in data_obj.items():
                                                            if isinstance(value, list):
                                                                for item in value[:10]:
                                                                    news_item = {
                                                                        'title': item.get('title') or item.get('name') or "无标题",
                                                                        'time': item.get('time') or item.get('date') or "",
                                                                        'hot': item.get('hot') or item.get('views') or "",
                                                                        'url': item.get('url') or item.get('link') or "#"
                                                                    }
                                                                    news_items.append(news_item)
                                                                break
                                                
                                                # Case 3: result itself is a list
                                                elif isinstance(result, list):
                                                    for item in result[:10]:
                                                         news_item = {
                                                            'title': item.get('title') or item.get('name') or "无标题",
                                                            'time': item.get('time') or item.get('date') or "",
                                                            'hot': item.get('hot') or item.get('views') or "",
                                                            'url': item.get('url') or item.get('link') or "#"
                                                        }
                                                         news_items.append(news_item)

                                                if news_items:
                                                    bot_response_content = json.dumps(news_items)
                                                    bot_msg_type = 'news'
                                                else:
                                                    # Fallback to generic text if parsing fails but request succeeded
                                                    bot_response_content = json.dumps(result, ensure_ascii=False)
                                                    bot_msg_type = 'text'

                                            else:
                                                # Default JSON dump for other interfaces
                                                bot_response_content = json.dumps(result, ensure_ascii=False)
                                                bot_msg_type = 'text'

                                        except Exception:
                                            bot_response_content = resp.text
                                            bot_msg_type = 'text'
                                    else:
                                        bot_response_content = f"接口请求失败: {resp.status_code}"
                                except Exception as e:
                                    bot_response_content = f"接口调用出错: {str(e)}"

                    if bot_response_content:
                         # Save Bot Message
                         save_message(bot_user['id'], current_room, bot_response_content, msg_type=bot_msg_type)
                         
                         # Broadcast Bot Message
                         bot_msg_to_send = {
                             'type': 'user',
                             'msg_type': bot_msg_type,
                             'sender': bot_user['username'],
                             'content': bot_response_content,
                             'created_at': 'Just now'
                         }
                         broadcast(current_room, bot_msg_to_send)
            
    except Exception:
        pass
    finally:
        if current_room in rooms and ws in rooms[current_room]:
            rooms[current_room].remove(ws)
        
        # Only remove from global map if it's the same socket (avoid removing the new login's socket)
        if connected_user_sockets.get(user_id) == ws:
            del connected_user_sockets[user_id]
            
        online_users[current_room].discard(nickname)
        
        broadcast(current_room, {'type':'users','users':sorted(list(online_users.get(current_room,set())))})
        broadcast(current_room, {'type': 'system', 'message': f'{nickname} 离开了聊天室。'})
        broadcast_users(current_room)

def broadcast(room_id, message_dict):
    if room_id in rooms:
        message_json = json.dumps(message_dict)
        for ws in rooms[room_id][:]:
            try:
                ws.send(message_json)
            except:
                if ws in rooms[room_id]:
                    rooms[room_id].remove(ws)

def broadcast_users(room_id):
    users = sorted(list(online_users.get(room_id, set())))
    broadcast(room_id, {'type': 'users', 'users': users})

if __name__ == '__main__':
    # Ensure DB is initialized
    init_db()
    
    config_path = os.path.join(base_dir, 'config.json')
    default_config = {"host": "0.0.0.0", "port": 5000, "debug": True}
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            cfg = json.load(f)
            host = cfg.get('host', default_config['host'])
            port = int(cfg.get('port', default_config['port']))
            debug = bool(cfg.get('debug', default_config['debug']))
    except Exception:
        host = default_config['host']
        port = default_config['port']
        debug = default_config['debug']

    print(f"Starting server with config: host={host}, port={port}, debug={debug}")
    app.run(host=host, port=port, debug=debug, threaded=True)
