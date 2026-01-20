document.addEventListener('DOMContentLoaded', function() {
    // --- Global Variables ---
    const appData = document.getElementById('app-data');
    if (!appData) return;

    let currentRoom = appData.dataset.roomName;
    const userId = appData.dataset.userId;
    const nickname = window.currentUserNickname || 'User';
    
    // --- UI Elements ---
    const chatMessages = document.getElementById('chat-messages');
    const messageInput = document.getElementById('message-input');
    const sendBtn = document.getElementById('send-btn');
    const onlineUsersList = document.getElementById('online-users');
    
    // Audio
    const sfxMsgIncoming = document.getElementById('sfx-msg-incoming');
    const sfxSelfSend = document.getElementById('sfx-self-send');
    const sfxUserJoin = document.getElementById('sfx-user-join');
    const sfxUserLeave = document.getElementById('sfx-user-leave');
    
    // Settings
    const toggleSfx = document.getElementById('toggle-sfx');
    let sfxEnabled = localStorage.getItem('sfxEnabled') !== 'false'; // default true
    if(toggleSfx) {
        toggleSfx.checked = sfxEnabled;
        toggleSfx.addEventListener('change', () => {
            sfxEnabled = toggleSfx.checked;
            localStorage.setItem('sfxEnabled', sfxEnabled);
        });
    }

    // --- Toast Notification ---
    window.showToast = function(message) {
        const toastBody = document.getElementById('toast-body');
        const toastEl = document.getElementById('liveToast');
        if (toastBody && toastEl) {
            toastBody.textContent = message;
            const toast = new bootstrap.Toast(toastEl);
            toast.show();
        } else {
            alert(message);
        }
    };

    // --- Right Panel Logic (Members & Online Users) ---
    const btnUsers = document.getElementById('btn-users');
    const btnOnlineUsers = document.getElementById('btn-online-users');
    
    const rightPanel = document.getElementById('right-panel');
    const rightPanelTitle = document.getElementById('right-panel-title');
    const rightPanelList = document.getElementById('right-panel-list');
    const btnClosePanel = document.getElementById('btn-close-panel');
    
    let currentRightPanelMode = null; // 'members' or 'online'
    let latestOnlineUsers = [];

    function toggleRightPanel(mode) {
        if (!rightPanel) return;
        
        // If already open in same mode, close it
        if (rightPanel.classList.contains('open') && currentRightPanelMode === mode) {
            closeRightPanel();
        } else {
            // Open or Switch mode
            openRightPanel(mode);
        }
    }

    function openRightPanel(mode) {
        currentRightPanelMode = mode;
        rightPanel.classList.add('open');
        
        if (mode === 'members') {
            if (rightPanelTitle) rightPanelTitle.textContent = '房间成员';
            fetchAndRenderMembers();
        } else if (mode === 'online') {
            if (rightPanelTitle) rightPanelTitle.textContent = '在线用户';
            renderListItems(latestOnlineUsers.map(u => ({ name: u, status: 'online' })));
        }
    }

    function closeRightPanel() {
        if (rightPanel) rightPanel.classList.remove('open');
        currentRightPanelMode = null;
    }

    if (btnClosePanel) {
        btnClosePanel.addEventListener('click', closeRightPanel);
    }

    if (btnUsers) {
        btnUsers.addEventListener('click', (e) => {
            e.stopPropagation();
            toggleRightPanel('members');
        });
    }

    if (btnOnlineUsers) {
        btnOnlineUsers.addEventListener('click', (e) => {
            e.stopPropagation();
            toggleRightPanel('online');
        });
    }
    
    // Close panel when clicking outside
    document.addEventListener('click', (e) => {
        if (rightPanel && rightPanel.classList.contains('open') && 
            !rightPanel.contains(e.target) && 
            !btnUsers.contains(e.target) && 
            !btnOnlineUsers.contains(e.target)) {
            closeRightPanel();
        }
    });

    function fetchAndRenderMembers() {
        const appData = document.getElementById('app-data');
        const roomId = appData ? appData.dataset.roomId : null;
        if (!roomId) return;
        
        if (rightPanelList) {
            rightPanelList.innerHTML = '<div class="text-center p-3"><div class="spinner-border text-primary" role="status"></div></div>';
        }

        $.get(`/api/room/${roomId}/members`, function(res) {
            if (currentRightPanelMode !== 'members') return;
            
            if (res.success) {
                renderListItems(res.members.map(m => ({
                    name: m.username,
                    role: m.role,
                    is_muted: m.is_muted,
                    status: 'offline'
                })));
            } else {
                if (rightPanelList) rightPanelList.innerHTML = `<div class="text-center text-danger p-3">${res.message}</div>`;
            }
        });
    }

    function renderListItems(items) {
        if (!rightPanelList) return;
        rightPanelList.innerHTML = '';
        
        if (!items || items.length === 0) {
            rightPanelList.innerHTML = '<li class="list-group-item text-center text-muted" style="border:none;">暂无用户</li>';
            return;
        }
        
        items.forEach(item => {
            const li = document.createElement('li');
            // Styles handled by CSS (#right-panel-list li)
            
            const hue = Math.abs([...item.name].reduce((a, c) => a + c.charCodeAt(0), 0)) % 360;
            const bg = `hsl(${hue},70%,60%)`;
            const initials = item.name.substring(0, 2).toUpperCase();
            
            let badges = '';
            if (item.role === 'owner') badges += '<span class="badge bg-warning text-dark ms-2" style="font-size:0.7em">房主</span>';
            else if (item.role === 'admin') badges += '<span class="badge bg-info text-dark ms-2" style="font-size:0.7em">房管</span>';
            if (item.is_muted) badges += '<span class="badge bg-danger ms-2" style="font-size:0.7em">禁言</span>';
            
            let statusDot = '';
            if (item.status === 'online') {
                statusDot = '<span class="status-dot"></span>';
            }

            li.innerHTML = `
                <div class="user-avatar-sm" style="background: ${bg};">${initials}</div>
                <div class="name">${escapeHtml(item.name)} ${badges}</div>
                ${statusDot}
            `;
            rightPanelList.appendChild(li);
        });
    }

    // --- WebSocket Connection ---
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    let socket = null;

    function connectWebSocket() {
        if (socket) {
            socket.close();
        }
        
        let socketUrl = `${protocol}//${window.location.host}/ws`;

        // Use configured WS server if available
        if (appData && appData.dataset.wsServerUrl) {
            const wsServer = appData.dataset.wsServerUrl.trim();
            if (wsServer) {
                // If the configured URL already contains protocol, use it
                if (wsServer.includes('://')) {
                    socketUrl = wsServer;
                } else {
                    // Otherwise construct it using current protocol
                    // Assume input is host:port
                    if (wsServer.endsWith('/ws')) {
                        socketUrl = `${protocol}//${wsServer}`;
                    } else {
                        socketUrl = `${protocol}//${wsServer}/ws`;
                    }
                }
            }
        }
        
        console.log('Connecting to WebSocket:', socketUrl);
        socket = new WebSocket(socketUrl);
        window.chatSocket = socket;

        socket.onopen = function() {
            console.log('Connected to chat server');
            appendSystemMessage('已连接到服务器');
            scrollToBottom();
        };

        socket.onmessage = function(event) {
            const data = JSON.parse(event.data);
            handleMessage(data);
        };

        socket.onclose = function() {
            console.log('Disconnected from chat server');
            // appendSystemMessage('连接已断开'); // Avoid spamming on switch
        };

        socket.onerror = function(error) {
            console.error('WebSocket Error:', error);
        };
    }

    // Initial connection
    connectWebSocket();

    // --- Message Handling ---
    function handleMessage(data) {
        switch(data.type) {
            case 'system':
                appendSystemMessage(data.message);
                if (data.action === 'force_logout') {
                    alert(data.message);
                    window.location.href = '/logout';
                } else if (data.action === 'room_kicked') {
                    alert(data.message);
                    // Refresh room list or switch to default
                    location.reload(); 
                }
                break;
            case 'user':
                appendUserMessage(data);
                if (data.sender !== nickname && sfxEnabled && sfxMsgIncoming) {
                    sfxMsgIncoming.play().catch(()=>{});
                }
                // Mark as read immediately since we are viewing the room
                if (data.id && appData && appData.dataset.roomId) {
                    markRoomAsRead(appData.dataset.roomId, data.id);
                }
                break;
            case 'users':
                updateOnlineUsers(data.users);
                break;
            case 'room_list_update':
                // Optional: refresh room list via API if needed
                break;
        }
        scrollToBottom();
    }

    function appendSystemMessage(text) {
        const div = document.createElement('div');
        div.className = 'system-message';
        div.textContent = text;
        chatMessages.appendChild(div);
    }

    // Shared rendering logic
    function renderMessageContent(msgType, content) {
        let contentHtml = '';
        if (msgType === 'image') {
            contentHtml = `<img src="${escapeHtml(content)}" class="img-fluid rounded" style="max-width: 300px;">`;
        } else if (msgType === 'video') {
            contentHtml = `<video src="${escapeHtml(content)}" controls class="img-fluid rounded" style="max-width: 300px;"></video>`;
        } else if (msgType === 'file') {
             contentHtml = `<a href="${escapeHtml(content)}" target="_blank" class="text-decoration-none"><i class="fas fa-file-download"></i> 下载文件</a>`;
        } else if (msgType === 'weather') {
            try {
                const weather = typeof content === 'string' ? JSON.parse(content) : content;
                let bgGradient = 'linear-gradient(135deg, #f6d365 0%, #fda085 100%)'; // sunny default
                let icon = '☀️';
                if(weather.state === 'rainy') {
                    bgGradient = 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)';
                    icon = '🌧️';
                } else if(weather.state === 'cloudy') {
                    bgGradient = 'linear-gradient(135deg, #bdc3c7 0%, #2c3e50 100%)';
                    icon = '☁️';
                } else if(weather.state === 'snowy') {
                    bgGradient = 'linear-gradient(135deg, #e6dada 0%, #274046 100%)';
                    icon = '❄️';
                }

                contentHtml = `
                    <div class="weather-card p-3 rounded text-white" style="background: ${bgGradient}; min-width: 250px;">
                        <div class="d-flex justify-content-between align-items-center mb-2">
                            <div>
                                <h5 class="m-0">${escapeHtml(weather.city)}</h5>
                                <small style="opacity: 0.8; font-size: 0.8rem;">${escapeHtml(weather.time || '')}</small>
                            </div>
                            <span style="font-size: 1.5rem;">${icon}</span>
                        </div>
                        <div class="display-4 fw-bold mb-2">${escapeHtml(weather.temp)}</div>
                        <p class="m-0">${escapeHtml(weather.desc)}</p>
                    </div>
                `;
            } catch(e) {
                console.error("Weather parse error:", e);
                contentHtml = escapeHtml(typeof content === 'string' ? content : JSON.stringify(content));
            }
        } else if (msgType === 'music') {
            try {
                const music = typeof content === 'string' ? JSON.parse(content) : content;
                // Immersive Music Card Design
                // Use cover if available, otherwise a gradient placeholder
                const coverUrl = music.cover || 'https://images.unsplash.com/photo-1470225620780-dba8ba36b745?w=300&h=300&fit=crop';
                const bgStyle = `background: linear-gradient(rgba(0,0,0,0.7), rgba(0,0,0,0.7)), url('${coverUrl}') center/cover no-repeat;`;
                
                // Unique ID for this audio player to handle play events if needed
                const audioId = 'audio-' + Math.random().toString(36).substr(2, 9);
                
                contentHtml = `
                    <div class="music-card-immersive rounded overflow-hidden shadow-lg position-relative" style="min-width: 280px; max-width: 320px; ${bgStyle} transition: transform 0.2s;">
                        <!-- Spinning Vinyl Animation (only spins when playing - logic added below via JS listener if possible, simplified here) -->
                        <div class="p-4 text-center">
                            <div class="vinyl-record rounded-circle mx-auto mb-3 shadow-lg" style="width: 120px; height: 120px; background: url('${coverUrl}') center/cover; border: 4px solid #111; animation: spin 4s linear infinite; animation-play-state: paused;" id="vinyl-${audioId}">
                                <div class="center-hole bg-dark rounded-circle position-absolute top-50 start-50 translate-middle" style="width: 20px; height: 20px; border: 2px solid #333;"></div>
                            </div>
                            
                            <h5 class="text-white mb-1 text-truncate fw-bold" title="${escapeHtml(music.title)}">${escapeHtml(music.title)}</h5>
                            <p class="text-white-50 small mb-3 text-truncate">${escapeHtml(music.author || '未知歌手')}</p>
                            
                            <!-- Custom Audio Player Style -->
                            <div class="d-flex align-items-center justify-content-center bg-white bg-opacity-10 rounded-pill p-1 backdrop-blur">
                                <audio id="${audioId}" src="${escapeHtml(music.url)}" class="w-100" style="height: 30px; opacity: 0.9;" controls 
                                    onplay="document.getElementById('vinyl-${audioId}').style.animationPlayState='running'" 
                                    onpause="document.getElementById('vinyl-${audioId}').style.animationPlayState='paused'" 
                                    onended="document.getElementById('vinyl-${audioId}').style.animationPlayState='paused'"
                                    onerror="this.style.display='none'; this.parentElement.innerHTML='<span class=\'text-white small\'>⚠️ 播放失败：资源已失效</span>'; document.getElementById('vinyl-${audioId}').style.animationPlayState='paused';"
                                ></audio>
                            </div>
                        </div>
                        
                        <!-- Decorative Elements -->
                        <div class="position-absolute top-0 end-0 p-2 text-white-50">
                            <i class="fas fa-music"></i>
                        </div>
                    </div>
                    <style>
                        @keyframes spin { 100% { transform: rotate(360deg); } }
                        .backdrop-blur { backdrop-filter: blur(5px); }
                    </style>
                `;
            } catch(e) {
                console.error("Music parse error:", e);
                contentHtml = escapeHtml(typeof content === 'string' ? content : JSON.stringify(content));
            }
        } else if (msgType === 'news') {
            try {
                const newsList = typeof content === 'string' ? JSON.parse(content) : content;
                let listHtml = '<div class="list-group list-group-flush">';
                
                newsList.forEach((item, index) => {
                    // Hot index badge color
                    let badgeClass = 'bg-secondary';
                    if (index === 0) badgeClass = 'bg-danger';
                    else if (index === 1) badgeClass = 'bg-warning text-dark';
                    else if (index === 2) badgeClass = 'bg-info text-dark';
                    
                    listHtml += `
                        <a href="${escapeHtml(item.url)}" target="_blank" class="list-group-item list-group-item-action border-0 p-3 mb-2 rounded shadow-sm d-flex align-items-start news-item-hover" style="background: rgba(255,255,255,0.95);">
                            <div class="me-3 mt-1">
                                <span class="badge ${badgeClass} rounded-pill" style="min-width: 24px;">${index + 1}</span>
                            </div>
                            <div class="flex-grow-1">
                                <h6 class="mb-1 text-dark fw-bold line-clamp-2">${escapeHtml(item.title)}</h6>
                                <div class="d-flex justify-content-between align-items-center mt-2">
                                    <small class="text-muted" style="font-size: 0.8rem;">
                                        <i class="far fa-clock me-1"></i>${escapeHtml(item.time)}
                                    </small>
                                    ${item.hot ? `<span class="badge bg-light text-secondary border"><i class="fas fa-fire text-danger me-1"></i>${escapeHtml(item.hot)}</span>` : ''}
                                </div>
                            </div>
                            <div class="ms-2 text-muted">
                                <i class="fas fa-chevron-right small"></i>
                            </div>
                        </a>
                    `;
                });
                listHtml += '</div>';
                
                // Immersive News Container
                contentHtml = `
                    <div class="news-card-immersive rounded-3 overflow-hidden shadow" style="min-width: 300px; max-width: 400px; background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%);">
                        <div class="p-3 bg-primary bg-gradient text-white d-flex justify-content-between align-items-center">
                            <h6 class="m-0 fw-bold"><i class="fas fa-newspaper me-2"></i> 今日热点</h6>
                            <span class="badge bg-white text-primary">${new Date().toLocaleDateString()}</span>
                        </div>
                        <div class="news-list-container p-2" style="max-height: 400px; overflow-y: auto;">
                            ${listHtml}
                        </div>
                        <div class="p-2 bg-light text-center border-top">
                            <small class="text-muted">点击查看详情</small>
                        </div>
                    </div>
                    <style>
                        .news-item-hover:hover { transform: translateY(-2px); transition: transform 0.2s; background: #fff !important; }
                        .line-clamp-2 { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
                        /* Custom scrollbar for news list */
                        .news-list-container::-webkit-scrollbar { width: 6px; }
                        .news-list-container::-webkit-scrollbar-track { background: rgba(0,0,0,0.05); }
                        .news-list-container::-webkit-scrollbar-thumb { background: rgba(0,0,0,0.2); border-radius: 3px; }
                    </style>
                `;
            } catch(e) {
                console.error("News parse error:", e);
                contentHtml = escapeHtml(typeof content === 'string' ? content : JSON.stringify(content));
            }
        } else if (msgType === 'movie') {
            // Immersive Movie Card (Iframe with 4:3 Aspect Ratio)
            contentHtml = `
                <div class="movie-card p-2 rounded bg-dark" style="max-width: 600px; width: 100%;">
                    <div class="d-flex justify-content-between align-items-center mb-2 text-white px-1">
                        <small><i class="fas fa-film me-2"></i>视频播放</small>
                        <small class="text-white-50">来源于第三方接口</small>
                    </div>
                    <div class="ratio ratio-4x3 bg-black rounded overflow-hidden shadow-lg border border-secondary">
                         <iframe src="${escapeHtml(content)}" allowfullscreen class="w-100 h-100" style="border:0;"></iframe>
                    </div>
                </div>
            `;
        } else {
            contentHtml = escapeHtml(content);
        }
        return contentHtml;
    }

    function hydrateMessages() {
        const specialMessages = document.querySelectorAll('.message-content[data-msg-type]');
        specialMessages.forEach(el => {
            const msgType = el.dataset.msgType;
            const content = el.dataset.content;
            
            // Only hydrate if not 'text' (text is already rendered by server)
            // But if text needs special formatting later, we can do it here too.
            // Currently server handles text.
            if (msgType && msgType !== 'text') {
                el.innerHTML = renderMessageContent(msgType, content);
            }
        });
    }

    function appendUserMessage(msg) {
        const div = document.createElement('div');
        const isSelf = msg.sender === nickname;
        div.className = `message ${isSelf ? 'self' : 'other'}`;
        
        const contentHtml = renderMessageContent(msg.msg_type, msg.content);
        
        div.innerHTML = `
            <div class="message-sender">${escapeHtml(msg.sender)}</div>
            <div class="message-content">${contentHtml}</div>
        `;
        chatMessages.appendChild(div);
    }

    function updateOnlineUsers(users) {
        // Also update the count in modal header
        const countSpan = document.getElementById('online-users-count');
        if (countSpan) countSpan.textContent = users.length;

        const onlineUsersList = document.getElementById('online-users');
        if (!onlineUsersList) return;
        
        onlineUsersList.innerHTML = '';
        
        if (users.length === 0) {
             onlineUsersList.innerHTML = '<li class="list-group-item text-center text-muted">暂无在线用户</li>';
             return;
        }

        users.forEach(u => {
            const li = document.createElement('li');
            li.className = 'list-group-item d-flex align-items-center';
            
            // Generate avatar
            const hue = Math.abs([...u].reduce((a, c) => a + c.charCodeAt(0), 0)) % 360;
            const bg = `hsl(${hue},70%,60%)`;
            const initials = u.substring(0, 2).toUpperCase();

            li.innerHTML = `
                <div class="user-avatar-sm me-3" style="background: ${bg}; width: 32px; height: 32px; font-size: 12px; line-height: 32px;">${initials}</div>
                <span>${escapeHtml(u)}</span>
                <span class="ms-auto badge bg-success rounded-pill" style="font-size: 0.6em;">在线</span>
            `;
            onlineUsersList.appendChild(li);
        });
    }

    // --- Sending Messages ---
    function sendMessage() {
        const content = messageInput.value.trim();
        if (!content) return;
        
        console.log(`DEBUG: Sending message: '${content}'`);
        
        if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({
                type: 'message',
                content: content
            }));
            console.log(`DEBUG: Message sent via WebSocket: '${content}'`);
            messageInput.value = '';
            if (sfxEnabled && sfxSelfSend) sfxSelfSend.play().catch(()=>{});
        } else {
            showToast('未连接到服务器');
            console.error('DEBUG: WebSocket not open, state:', socket ? socket.readyState : 'null');
        }
    }

    if (sendBtn) {
        sendBtn.addEventListener('click', sendMessage);
    }

    if (messageInput) {
        messageInput.addEventListener('keypress', function(e) {
            if (e.key === 'Enter') {
                sendMessage();
            }
        });
    }

    // --- Helpers ---
    function scrollToBottom() {
        if(chatMessages) chatMessages.scrollTop = chatMessages.scrollHeight;
    }
    
    // Initial scroll
    scrollToBottom();

    // --- Sidebar & Panels ---
    // (Right panel logic moved to top)
    
    // --- Emoji Logic ---
    const btnEmoji = document.getElementById('btn-emoji');
    const emojiPanel = document.getElementById('emoji-panel');
    const btnCloseEmoji = document.getElementById('btn-close-emoji');
    const emojiGrid = document.getElementById('emoji-grid');
    
    const nativeEmojis = [
        '😀', '😃', '😄', '😁', '😆', '😅', '😂', '🤣', '😊', '😇',
        '🙂', '🙃', '😉', '😌', '😍', '🥰', '😘', '😗', '😙', '😚',
        '😋', '😛', '😝', '😜', '🤪', '🤨', '🧐', '🤓', '😎', '🤩',
        '🥳', '😏', '😒', '😞', '😔', '😟', '😕', '🙁', '☹️', '😣',
        '😖', '😫', '😩', '🥺', '😢', '😭', '😤', '😠', '😡', '🤬',
        '🤯', '😳', '🥵', '🥶', '😱', '😨', '😰', '😥', '😓', '🤗',
        '🤔', '🤭', '🤫', '🤥', '😶', '😐', '😑', '😬', '🙄', '😯',
        '😦', '😧', '😮', '😲', '🥱', '😴', '🤤', '😪', '😵', '🤐',
        '🥴', '🤢', '🤮', '🤧', '😷', '🤒', '🤕', '🤑', '🤠', '😈',
        '👿', '👹', '👺', '🤡', '💩', '👻', '💀', '☠️', '👽', '👾',
        '🤖', '🎃', '😺', '😸', '😹', '😻', '😼', '😽', '🙀', '😿',
        '😾', '👋', '🤚', '🖐', '✋', '🖖', '👌', '🤏', '✌️', '🤞',
        '🤟', '🤘', '🤙', '👈', '👉', '👆', '🖕', '👇', '☝️', '👍',
        '👎', '✊', '👊', '🤛', '🤜', '👏', '🙌', '👐', '🤲', '🤝',
        '🙏', '✍️', '💅', '🤳', '💪', '🧠', '🦴', '👀', '👁', '👄',
        '💋', '👅', '👃', '👂', '🦻', '🦶', '🦵', '🦿', '🦾', '👶',
        '🧒', '👦', '👧', '🧑', '👱', '👨', '🧔', '👨‍🦰', '👨‍🦱', '👨‍🦳',
        '👨‍🦲', '👩', '👩‍🦰', '👩‍🦱', '👩‍🦳', '👩‍🦲', '👱‍♀️', '👱‍♂️', '🧓', '👴',
        '👵', '🙍', '🙍‍♂️', '🙍‍♀️', '🙎', '🙎‍♂️', '🙎‍♀️', '🙅', '🙅‍♂️', '🙅‍♀️',
        '🙆', '🙆‍♂️', '🙆‍♀️', '💁', '💁‍♂️', '💁‍♀️', '🙋', '🙋‍♂️', '🙋‍♀️', '🧏',
        '🧏‍♂️', '🧏‍♀️', '🙇', '🙇‍♂️', '🙇‍♀️', '🤦', '🤦‍♂️', '🤦‍♀️', '🤷', '🤷‍♂️',
        '🤷‍♀️', '❤️', '🧡', '💛', '💚', '💙', '💜', '🖤', '🤍', '🤎',
        '💔', '❣️', '💕', '💞', '💓', '💗', '💖', '💘', '💝', '💟'
    ];

    function renderEmojiGrid() {
        if (!emojiGrid) return;
        emojiGrid.innerHTML = '';
        nativeEmojis.forEach(emoji => {
            const span = document.createElement('span');
            span.textContent = emoji;
            span.className = 'emoji-item';
            span.style.cursor = 'pointer';
            span.style.fontSize = '1.5rem';
            span.style.padding = '5px';
            span.style.userSelect = 'none';
            span.style.display = 'inline-block';
            span.onclick = () => {
                insertAtCursor(messageInput, emoji);
            };
            emojiGrid.appendChild(span);
        });
    }

    // Helper to insert text at cursor position
    function insertAtCursor(myField, myValue) {
        if (document.selection) {
            myField.focus();
            sel = document.selection.createRange();
            sel.text = myValue;
        } else if (myField.selectionStart || myField.selectionStart == '0') {
            var startPos = myField.selectionStart;
            var endPos = myField.selectionEnd;
            myField.value = myField.value.substring(0, startPos)
                + myValue
                + myField.value.substring(endPos, myField.value.length);
            myField.selectionStart = startPos + myValue.length;
            myField.selectionEnd = startPos + myValue.length;
        } else {
            myField.value += myValue;
        }
        myField.focus();
    }

    function toggleEmojiPanel(forceState) {
        if (!emojiPanel) return;
        
        if (typeof forceState === 'boolean') {
            if (forceState) emojiPanel.classList.add('show');
            else emojiPanel.classList.remove('show');
        } else {
            emojiPanel.classList.toggle('show');
        }
        
        if (emojiPanel.classList.contains('show') && emojiGrid && emojiGrid.children.length === 0) {
            renderEmojiGrid();
        }
    }

    if(btnEmoji) {
        btnEmoji.addEventListener('click', (e) => {
            e.stopPropagation();
            toggleEmojiPanel();
        });
    }

    if(btnCloseEmoji) {
        btnCloseEmoji.addEventListener('click', (e) => {
            e.stopPropagation();
            toggleEmojiPanel(false);
        });
    }

    // Close emoji panel when clicking outside
    document.addEventListener('click', (e) => {
        if (emojiPanel && emojiPanel.classList.contains('show') && 
            !emojiPanel.contains(e.target) && 
            !btnEmoji.contains(e.target)) {
            toggleEmojiPanel(false);
        }
    });

    const btnAttach = document.getElementById('btn-attach');
    const attachPanel = document.getElementById('attach-panel');
    const btnCloseAttach = document.getElementById('btn-close-attach');

    if(btnAttach && attachPanel) {
        btnAttach.addEventListener('click', () => attachPanel.classList.add('show'));
    }
    if(btnCloseAttach && attachPanel) {
        btnCloseAttach.addEventListener('click', () => attachPanel.classList.remove('show'));
    }

    // --- Attachment Logic ---
    function uploadFile(file, type) {
        const formData = new FormData();
        formData.append('file', file);

        // Show loading toast
        showToast('正在上传...');

        $.ajax({
            url: '/api/upload',
            type: 'POST',
            data: formData,
            processData: false,
            contentType: false,
            success: function(res) {
                if (res.success) {
                    // Send message via WebSocket
                    if (socket && socket.readyState === WebSocket.OPEN) {
                        socket.send(JSON.stringify({
                            type: res.type || type, // Use server detected type or fallback
                            content: res.url
                        }));
                        if (sfxEnabled && sfxSelfSend) sfxSelfSend.play().catch(()=>{});
                        attachPanel.classList.remove('show');
                        showToast('发送成功');
                    } else {
                        showToast('未连接到服务器');
                    }
                } else {
                    showToast('上传失败: ' + res.message);
                }
            },
            error: function() {
                showToast('上传出错');
            }
        });
    }

    const inputImage = document.getElementById('input-image');
    const inputVideo = document.getElementById('input-video');
    const inputFile = document.getElementById('input-file');
    const inputStickers = document.getElementById('input-stickers');
    const inputLink = document.getElementById('input-link');
    const btnSendLink = document.getElementById('btn-send-link');

    if (inputImage) {
        inputImage.addEventListener('change', function() {
            if (this.files && this.files[0]) {
                uploadFile(this.files[0], 'image');
                this.value = ''; // Reset input
            }
        });
    }

    if (inputVideo) {
        inputVideo.addEventListener('change', function() {
            if (this.files && this.files[0]) {
                uploadFile(this.files[0], 'video');
                this.value = '';
            }
        });
    }

    if (inputFile) {
        inputFile.addEventListener('change', function() {
            if (this.files && this.files[0]) {
                uploadFile(this.files[0], 'file');
                this.value = '';
            }
        });
    }

    if (inputStickers) {
        inputStickers.addEventListener('change', function() {
            if (this.files && this.files.length > 0) {
                Array.from(this.files).forEach(file => {
                    uploadFile(file, 'image');
                });
                this.value = '';
            }
        });
    }

    if (btnSendLink && inputLink) {
        btnSendLink.addEventListener('click', function() {
            const link = inputLink.value.trim();
            if (!link) return;

            // Basic validation
            if (!link.startsWith('http://') && !link.startsWith('https://')) {
                showToast('链接必须以 http:// 或 https:// 开头');
                return;
            }

            if (socket && socket.readyState === WebSocket.OPEN) {
                socket.send(JSON.stringify({
                    type: 'message',
                    msg_type: 'link',
                    content: link
                }));
                
                inputLink.value = '';
                attachPanel.classList.remove('show');
                if (sfxEnabled && sfxSelfSend) sfxSelfSend.play().catch(()=>{});
            } else {
                showToast('未连接到服务器');
            }
        });
    }

    // --- SPA Logic & Navigation ---
    
    // Tab Switching
    const navChats = document.getElementById('nav-chats');
    const navFriends = document.getElementById('nav-friends');
    const chatsPanel = document.getElementById('chats-panel');
    const friendsPanel = document.getElementById('friends-panel');

    if (navChats && navFriends && chatsPanel && friendsPanel) {
        navChats.addEventListener('click', (e) => {
            e.preventDefault();
            navChats.classList.add('active');
            navFriends.classList.remove('active');
            chatsPanel.style.display = 'block';
            friendsPanel.style.display = 'none';
        });

        navFriends.addEventListener('click', (e) => {
            e.preventDefault();
            navFriends.classList.add('active');
            navChats.classList.remove('active');
            chatsPanel.style.display = 'none';
            friendsPanel.style.display = 'block';
            fetchFriends();
        });
    }

    // Room Switching
    window.switchRoom = function(roomName) {
        // Update UI immediately for responsiveness
        const links = document.querySelectorAll('.list-item');
        links.forEach(l => l.classList.remove('active'));
        // Find the link that was clicked (approximate)
        // Actually, we re-render or just update classes.
        // For simplicity, let's just do the AJAX switch.
        
        $.ajax({
            url: '/api/room/switch',
            type: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ room_name: roomName }),
            success: function(res) {
                if (res.success) {
                    // Update App Data
                    appData.dataset.roomName = res.room_name;
                    appData.dataset.roomId = res.room_id;
                    appData.dataset.roomCode = res.room_code;
                    appData.dataset.userRole = res.user_role;
                    currentRoom = res.room_name;

                    // Update URL
                    history.pushState({room: roomName}, '', `/room/${roomName}`);

                    // Update Header
                    const headerTitle = document.querySelector('.chat-header h5');
                    if (headerTitle) {
                        headerTitle.innerHTML = `${escapeHtml(roomName)} 
                            ${res.room_code ? `<span class="badge bg-secondary ms-2" style="font-size: 0.7em; cursor: pointer;" title="点击复制" onclick="navigator.clipboard.writeText('${res.room_code}'); showToast('房间号已复制');">ID: ${res.room_code}</span>` : ''}`;
                    }
                    const headerIcon = document.querySelector('.header-info .item-icon');
                    if (headerIcon) headerIcon.textContent = roomName.substring(0,2);

                    // Update Manage Button Visibility
                    const btnManage = document.getElementById('btn-manage-room');
                    if (btnManage) {
                        if (['owner', 'admin'].includes(res.user_role)) {
                            btnManage.style.display = 'inline-block';
                        } else {
                            btnManage.style.display = 'none';
                        }
                    }

                    // Clear Messages
                    chatMessages.innerHTML = '';
                    appendSystemMessage('正在切换房间...');

                    // Reconnect WebSocket (this will join the new room on server side via session)
                    connectWebSocket();

                    // Fetch History
                    fetchMessages(roomName);

                    // Update Active Class in List
                    document.querySelectorAll('#room-list-container .list-item').forEach(el => {
                        if (el.querySelector('.item-title').textContent === roomName) {
                            el.classList.add('active');
                        } else {
                            el.classList.remove('active');
                        }
                    });

                } else {
                    showToast('切换房间失败: ' + res.message);
                }
            }
        });
    };

    function fetchMessages(roomName) {
        $.get(`/api/room/${roomName}/messages`, function(res) {
            if (res.success) {
                chatMessages.innerHTML = ''; // Clear "Switching..." message
                const dateDiv = document.createElement('div');
                dateDiv.className = 'message-date';
                dateDiv.textContent = '历史消息';
                chatMessages.appendChild(dateDiv);
                
                let lastMsgId = 0;
                res.messages.forEach(msg => {
                    if (msg.msg_type === 'system') {
                        appendSystemMessage(msg.content);
                    } else {
                        // Adapt msg object structure from API to handleMessage/appendUserMessage format
                        // API returns DB columns.
                        appendUserMessage({
                            id: msg.id,
                            sender: msg.sender,
                            content: msg.content,
                            msg_type: msg.msg_type
                        });
                        if (msg.id > lastMsgId) lastMsgId = msg.id;
                    }
                });
                
                // Hydrate special messages
                hydrateMessages();
                
                scrollToBottom();

                // Mark as read if we have messages
                if (lastMsgId > 0 && appData.dataset.roomId) {
                    markRoomAsRead(appData.dataset.roomId, lastMsgId);
                }
            }
        });
    }

    function markRoomAsRead(roomId, lastMsgId) {
        $.ajax({
            url: `/api/room/${roomId}/mark_read`,
            type: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ last_message_id: lastMsgId }),
            success: function(res) {
                if (res.success) {
                    removeRoomBadge(appData.dataset.roomName);
                }
            }
        });
    }

    function removeRoomBadge(roomName) {
        const listContainer = document.getElementById('room-list-container');
        if (!listContainer) return;
        
        listContainer.querySelectorAll('.list-item').forEach(el => {
            const titleEl = el.querySelector('.item-title');
            if (titleEl && titleEl.textContent === roomName) {
                const badge = el.querySelector('.badge');
                if (badge) badge.remove();
            }
        });
    }

    function fetchFriends() {
        const container = document.getElementById('friend-list-container');
        if (!container) return;
        
        container.innerHTML = '<div class="text-center p-3"><div class="spinner-border text-primary" role="status"></div></div>';
        
        $.get('/api/friends', function(friends) {
            container.innerHTML = '';
            if (friends.length === 0) {
                container.innerHTML = '<div class="text-center text-muted p-3">暂无好友</div>';
                return;
            }
            
            friends.forEach(f => {
                const el = document.createElement('div');
                el.className = 'list-item';
                // Random color for friend avatar
                const hue = Math.abs([...f.friend_name].reduce((a, c) => a + c.charCodeAt(0), 0)) % 360;
                
                el.innerHTML = `
                    <div class="item-icon" style="background-color: hsl(${hue}, 70%, 60%)">${f.friend_name.substring(0,2)}</div>
                    <div class="item-info">
                        <div class="item-title">${escapeHtml(f.friend_name)}</div>
                        <div class="item-subtitle text-muted small">ID: ${f.friend_id}</div>
                    </div>
                    <div class="item-meta">
                        <button class="btn btn-sm btn-icon"><i class="fas fa-comment"></i></button>
                    </div>
                `;
                container.appendChild(el);
            });
        });
    }

    // --- Form Handling (AJAX) ---
    
    // Helper to add room to list
    function addRoomToList(name) {
        const listContainer = document.getElementById('room-list-container');
        if (!listContainer) return;

        // Check if already exists
        let exists = false;
        listContainer.querySelectorAll('.list-item .item-title').forEach(t => {
            if (t.textContent === name) exists = true;
        });
        if (exists) return;

        const newLink = document.createElement('a');
        newLink.className = 'list-item text-decoration-none text-reset';
        newLink.href = 'javascript:void(0);';
        newLink.onclick = () => switchRoom(name);
        newLink.innerHTML = `
            <div class="item-icon bg-purple">${name.substring(0,2)}</div>
            <div class="item-info">
                <div class="item-title">${escapeHtml(name)}</div>
                <div class="item-subtitle text-truncate">暂无消息</div>
            </div>
            <div class="item-meta"></div>
        `;
        listContainer.prepend(newLink);
    }

    // Create Room
    $('#btnCreateRoomConfirm').click(function() {
        const name = $('#roomNameInput').val();
        if(!name) return;
        
        $.ajax({
            url: '/room/create',
            type: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ name: name }),
            success: function(res) {
                if(res.success) {
                    $('#createRoomModal').modal('hide');
                    $('#roomNameInput').val('');
                    showToast('创建成功，正在进入...');
                    
                    addRoomToList(name);
                    switchRoom(name);
                } else {
                    $('#createRoomError').text(res.message);
                }
            },
            error: function(err) {
                 $('#createRoomError').text('Error: ' + (err.responseJSON ? err.responseJSON.message : 'Unknown'));
            }
        });
    });

    // Join Room
    $('#btnJoinRoomConfirm').click(function() {
        const input = $('#joinRoomNameInput').val();
        if(!input) return;
        
        $.ajax({
            url: '/room/join',
            type: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ room_name: input }),
            success: function(res) {
                if(res.success) {
                    $('#joinRoomModal').modal('hide');
                    $('#joinRoomNameInput').val('');
                    
                    const targetRoom = res.redirect_to || input;
                    
                    showToast('加入成功');
                    addRoomToList(targetRoom);
                    switchRoom(targetRoom);
                } else {
                    $('#joinRoomError').text(res.message);
                }
            }
        });
    });

    // Add Friend
    $('#addFriendForm').submit(function(e) {
        e.preventDefault();
        const fid = $('#friendIdInput').val();
        if(!fid) return;
        
        $.ajax({
            url: '/friend/add',
            type: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ friend_id: fid }),
            success: function(res) {
                if(res.success) {
                    // $('#addFriendModal').modal('hide'); // Not using modal here, tab
                    $('#friendIdInput').val('');
                    showToast('好友请求已发送');
                    // Refresh friends list? 
                    // Actually request sent doesn't mean added.
                } else {
                    showToast(res.message);
                }
            }
        });
    });

    // Initial Hydration
    hydrateMessages();

    // Initial Mark as Read
    const chatMsgs = document.querySelectorAll('#chat-messages .message, #chat-messages .system-message');
    let lastId = 0;
    chatMsgs.forEach(msg => {
        const id = parseInt(msg.dataset.msgId);
        if (id && id > lastId) lastId = id;
    });
    
    if (lastId > 0 && appData && appData.dataset.roomId) {
        markRoomAsRead(appData.dataset.roomId, lastId);
    }

});

// --- Utility Functions ---
window.escapeHtml = function(unsafe) {
    if (!unsafe) return '';
    return unsafe
         .replace(/&/g, "&amp;")
         .replace(/</g, "&lt;")
         .replace(/>/g, "&gt;")
         .replace(/"/g, "&quot;")
         .replace(/'/g, "&#039;");
};

// --- Room Management Logic (Merged) ---
(function() {
    const btnManage = document.getElementById('btn-manage-room');
    const modalEl = document.getElementById('roomManagementModal');
    let managementModal = null;
    
    if (modalEl) {
        managementModal = new bootstrap.Modal(modalEl);
        
        modalEl.addEventListener('show.bs.modal', function() {
            fetchRoomManagementInfo();
        });
    }

    if (btnManage) {
        btnManage.addEventListener('click', () => {
            if (managementModal) managementModal.show();
        });
    }

    function fetchRoomManagementInfo() {
        const appData = document.getElementById('app-data');
        const roomId = appData ? appData.dataset.roomId : null;
        if (!roomId) return;

        $.get(`/api/room/${roomId}/management_info`, function(data) {
            if (data.success) {
                renderMembers(data.members, data.current_user_role);
                renderBanned(data.banned_users);
            } else {
                alert('获取信息失败: ' + data.message);
            }
        });
    }

    function renderMembers(members, myRole) {
        const tbody = document.getElementById('mgmt-members-tbody');
        const countSpan = document.getElementById('mgmt-members-count');
        if (!tbody) return;
        
        tbody.innerHTML = '';
        if (countSpan) countSpan.textContent = members.length;

        members.forEach(m => {
            const tr = document.createElement('tr');
            
            // Avatar color
            const hue = Math.abs([...m.username].reduce((a, c) => a + c.charCodeAt(0), 0)) % 360;
            const bg = `hsl(${hue},70%,60%)`;
            const initials = m.username.substring(0, 2).toUpperCase();

            // Status badges
            let statusHtml = '';
            if (m.is_muted) statusHtml += '<span class="badge bg-warning text-dark me-1">禁言</span>';
            if (m.role === 'owner') statusHtml += '<span class="badge bg-warning text-dark">房主</span>';
            else if (m.role === 'admin') statusHtml += '<span class="badge bg-info text-dark">房管</span>';
            else statusHtml += '<span class="badge bg-secondary">成员</span>';

            // Actions
            let actionsHtml = '';
            // Can manage if I am owner, or if I am admin and target is member
            const canManage = (myRole === 'owner' && m.role !== 'owner') || 
                              (myRole === 'admin' && m.role === 'member');
            
            if (canManage && m.username !== window.currentUserNickname) { // Cannot manage self in this list usually
                actionsHtml += `
                    <div class="btn-group btn-group-sm">
                        <button class="btn btn-outline-danger" onclick="sendRoomCommand('kick', '${m.username}')" title="踢出"><i class="fas fa-sign-out-alt"></i></button>
                        <button class="btn btn-outline-dark" onclick="sendRoomCommand('ban', '${m.username}')" title="封禁"><i class="fas fa-ban"></i></button>
                        <button class="btn btn-outline-warning" onclick="sendRoomCommand('mute', '${m.username}', ${m.is_muted ? 0 : 1})" title="${m.is_muted ? '解除禁言' : '禁言'}"><i class="fas fa-microphone-slash"></i></button>
                        ${myRole === 'owner' ? 
                            `<button class="btn btn-outline-info" onclick="sendRoomCommand('promote', '${m.username}', '${m.role === 'admin' ? 'member' : 'admin'}')" title="${m.role === 'admin' ? '撤销房管' : '设为房管'}"><i class="fas fa-user-shield"></i></button>` 
                            : ''}
                    </div>
                `;
            }

            tr.innerHTML = `
                <td>
                    <div class="d-flex align-items-center">
                        <div class="user-avatar-sm me-2" style="background: ${bg}">${initials}</div>
                        <span>${escapeHtml(m.username)}</span>
                    </div>
                </td>
                <td>${m.role}</td>
                <td>${statusHtml}</td>
                <td>${actionsHtml}</td>
            `;
            tbody.appendChild(tr);
        });
    }

    function renderBanned(users) {
        const tbody = document.getElementById('mgmt-banned-tbody');
        const countSpan = document.getElementById('mgmt-banned-count');
        if (!tbody) return;
        
        tbody.innerHTML = '';
        if (countSpan) countSpan.textContent = users.length;

        if (users.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">无封禁用户</td></tr>';
            return;
        }

        users.forEach(u => {
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td>${escapeHtml(u.username)}</td>
                <td>${u.banned_at}</td>
                <td>${escapeHtml(u.reason || '-')}</td>
                <td>
                    <button class="btn btn-sm btn-success" onclick="unbanUser(${u.id})">解封</button>
                </td>
            `;
            tbody.appendChild(tr);
        });
    }

    // Expose for onclick
    window.sendRoomCommand = function(type, username, extraParam) {
        if (!confirm(`确定要对 ${username} 执行此操作吗？`)) return;

        let payload = {
            type: type,
            target_username: username
        };

        if (type === 'mute') {
            payload.is_muted = extraParam; // 1 or 0
        }
        if (type === 'promote') {
            payload.role = extraParam; // 'admin' or 'member'
        }

        if (window.chatSocket && window.chatSocket.readyState === WebSocket.OPEN) {
            window.chatSocket.send(JSON.stringify(payload));
            // Slight delay to allow WS to process, then refresh list
            setTimeout(fetchRoomManagementInfo, 500);
        } else {
            alert('未连接到服务器');
        }
    };

    window.unbanUser = function(userId) {
        if (!confirm('确定要解封该用户吗？')) return;

        const appData = document.getElementById('app-data');
        const roomId = appData ? appData.dataset.roomId : null;

        $.ajax({
            url: `/api/room/${roomId}/unban`,
            type: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ target_user_id: userId }),
            success: function(res) {
                if (res.success) {
                    showToast('解封成功');
                    fetchRoomManagementInfo();
                } else {
                    alert('操作失败: ' + res.message);
                }
            }
        });
    };

})();
