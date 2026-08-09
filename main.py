import sqlite3
import random
import json
import re
import io
from datetime import datetime, timedelta
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Depends, status, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

# 文件解析拓展库
import docx
from pypdf import PdfReader
from PIL import Image
try:
    import pytesseract
except ImportError:
    pytesseract = None

app = FastAPI(title="中考英语全量防漏与多用户学习系统")
DB_PATH = "progress_tracker.db"

EBBINGHAUS_INTERVALS = [1, 2, 4, 7, 15, 30]

ENCOURAGEMENTS = [
    "🌟 太棒了！知识网又织密了一个节点！",
    "🎯 准确率极高！固定搭配与短语考点轻松拿捏！",
    "⚡ 熟练度+1！你的英语知识网正在消除漏洞！",
    "🔥 状态火热！听力、写作与短语运用全面掌握！",
    "💪 太厉害了！课本原句和真题短语变式都被你攻克了！"
]

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    
    # 用户表
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL
    );
    ''')

    # 词汇表（关联 user_id）
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS vocabulary (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        word TEXT NOT NULL,
        phonetic TEXT,
        meaning TEXT NOT NULL,
        category_topic TEXT DEFAULT '自定义扩展',
        category_pos TEXT DEFAULT '未分类',
        example_sentence TEXT,
        derived_words TEXT,          
        collocations TEXT,           
        writing_tips TEXT,           
        exercise_question TEXT,      
        exercise_answer TEXT,        
        exercise_variations TEXT,    
        source_label TEXT DEFAULT '用户自主上传',
        review_stage INTEGER DEFAULT 0,
        next_review_date DATE DEFAULT CURRENT_DATE,
        is_learned INTEGER DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users (id)
    );
    ''')
    conn.commit()
    conn.close()

@app.on_event("startup")
def startup_event():
    init_db()

# ---- 文本提取与短语解析 ----

def extract_text_from_file(file_bytes: bytes, filename: str) -> str:
    ext = filename.split('.')[-1].lower()
    text = ""
    if ext == 'txt':
        text = file_bytes.decode('utf-8', errors='ignore')
    elif ext == 'docx':
        doc = docx.Document(io.BytesIO(file_bytes))
        text = "\n".join([p.text for p in doc.paragraphs if p.text.strip()])
    elif ext == 'pdf':
        reader = PdfReader(io.BytesIO(file_bytes))
        for page in reader.pages:
            t = page.extract_text()
            if t: text += t + "\n"
    elif ext in ['png', 'jpg', 'jpeg']:
        if pytesseract:
            image = Image.open(io.BytesIO(file_bytes))
            text = pytesseract.image_to_string(image, lang='eng+chi_sim')
    return text

def parse_words_from_text(text: str):
    parsed = []
    lines = text.split('\n')
    for line in lines:
        line = line.strip()
        if not line:
            continue
        match = re.search(r'^([a-zA-Z\s\-]+)(?:\s+([/\[].*?[/\]]))?\s+(.+)$', line)
        if match:
            word = match.group(1).strip()
            phonetic = match.group(2) if match.group(2) else ""
            rest = match.group(3).strip()
            collocations = rest if ("；" in rest or "短语" in rest or "搭配" in rest) else ""
            if len(word) > 1:
                parsed.append((word, phonetic, rest, collocations))
        else:
            parts = line.split(maxsplit=1)
            if len(parts) == 2 and re.match(r'^[a-zA-Z\s]+$', parts[0]):
                parsed.append((parts[0].strip(), "", parts[1].strip(), ""))
    return parsed

# ---- 页面渲染（主界面含注册/登录与四大功能板块） ----

@app.get("/", response_class=HTMLResponse)
def render_index():
    return """
    <!DOCTYPE html>
    <html lang="zh-CN">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>中考英语防漏与个性化记忆系统</title>
        <script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>
        <style>
            body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f1f5f9; padding: 20px; color: #1e293b; }
            .container { max-width: 950px; margin: 0 auto; }
            
            .auth-box { background: #fff; padding: 30px; border-radius: 12px; max-width: 400px; margin: 50px auto; box-shadow: 0 4px 10px rgba(0,0,0,0.05); }
            .auth-box input { width: 100%; padding: 10px; margin: 8px 0; border: 1px solid #cbd5e1; border-radius: 6px; box-sizing: border-box; }
            .auth-box button { width: 100%; padding: 10px; background: #2563eb; color: #fff; border: none; border-radius: 6px; font-weight: bold; cursor: pointer; margin-top: 10px; }

            .user-bar { display: flex; justify-content: space-between; align-items: center; background: #fff; padding: 12px 20px; border-radius: 10px; margin-bottom: 15px; }

            .dashboard { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 20px; }
            .dash-card { background: #fff; padding: 14px; border-radius: 10px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.04); }
            .dash-num { font-size: 20px; font-weight: bold; color: #2563eb; margin-top: 4px; }
            .dash-label { font-size: 11px; color: #64748b; }

            .nav-tabs { display: flex; gap: 4px; border-bottom: 2px solid #e2e8f0; margin-bottom: 15px; }
            .tab-btn { background: #e2e8f0; border: none; padding: 10px 16px; border-radius: 8px 8px 0 0; font-weight: bold; cursor: pointer; color: #475569; }
            .tab-btn.active { background: #fff; color: #2563eb; border-top: 3px solid #2563eb; }

            .card { background: #fff; border-radius: 0 12px 12px 12px; padding: 22px; margin-bottom: 20px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); }
            
            /* 任务总览表格与删除样式 */
            .task-table { width: 100%; border-collapse: collapse; margin-top: 10px; }
            .task-table th, .task-table td { text-align: left; padding: 10px; border-bottom: 1px solid #e2e8f0; font-size: 14px; }
            .task-table th { background: #f8fafc; color: #64748b; }
            .del-btn { background: #fee2e2; color: #dc2626; border: none; padding: 4px 10px; border-radius: 4px; cursor: pointer; font-size: 12px; font-weight: bold; }

            .tag { display: inline-block; background: #eff6ff; color: #2563eb; font-size: 12px; font-weight: 600; padding: 4px 8px; border-radius: 4px; margin-bottom: 8px; }
            .word-title { font-size: 26px; font-weight: bold; color: #0f172a; }
            .phonetic { color: #64748b; font-size: 14px; margin-left: 8px; }
            .meaning { margin: 8px 0 12px; font-size: 16px; font-weight: 500; }
            
            .box { background: #f8fafc; border-left: 4px solid #3b82f6; padding: 10px 14px; margin-top: 10px; border-radius: 0 8px 8px 0; font-size: 14px; }
            .box-phrase { border-left-color: #ec4899; background: #fdf2f8; }
            .box-exercise { border-left-color: #10b981; }
            .box-title { font-size: 11px; font-weight: bold; color: #64748b; margin-bottom: 3px; }

            .btn-group { display: flex; gap: 8px; margin-top: 18px; justify-content: flex-end; }
            .btn { border: none; padding: 8px 14px; border-radius: 6px; font-weight: 600; font-size: 13px; cursor: pointer; }
            .btn-easy { background: #10b981; color: white; }
            .btn-good { background: #3b82f6; color: white; }
            .btn-wrong { background: #f1f5f9; color: #dc2626; }

            #tree-chart { width: 100%; height: 450px; background: #fff; border-radius: 12px; padding: 10px; box-sizing: border-box; }
            .upload-box { border: 2px dashed #cbd5e1; padding: 20px; border-radius: 8px; text-align: center; background: #f8fafc; }
            .upload-box input[type="file"] { display: none; }
            .file-label { background: #2563eb; color: #fff; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-weight: bold; font-size: 14px; display: inline-block; }

            #toast { position: fixed; top: 20px; right: 20px; background: #0f172a; color: #fff; padding: 12px 20px; border-radius: 8px; display: none; z-index: 1000; font-weight: 600; font-size: 14px; }
        </style>
    </head>
    <body>
        <div id="toast"></div>
        <div class="container">
            
            <!-- 登录与注册模块 -->
            <div id="auth-section" class="auth-box">
                <h3 id="auth-title" style="text-align:center; margin-top:0;">🔐 学生账号登录</h3>
                <input type="text" id="username" placeholder="请输入用户名">
                <input type="password" id="password" placeholder="请输入密码">
                <button id="auth-btn" onclick="handleAuth('login')">登 录</button>
                <div style="text-align:center; margin-top:15px; font-size:13px; color:#64748b;">
                    <span id="auth-toggle-text">还没有账号？</span>
                    <a href="javascript:void(0)" onclick="toggleAuthMode()" id="auth-toggle-btn" style="color:#2563eb; font-weight:bold;">立即注册账号</a>
                </div>
            </div>

            <!-- 主界面区（登录后显示） -->
            <div id="app-section" style="display:none;">
                <div class="user-bar">
                    <div>👤 当前登录学生：<b id="current-user-display" style="color:#2563eb;">-</b></div>
                    <button style="background:#f1f5f9; border:none; padding:6px 12px; border-radius:6px; cursor:pointer;" onclick="logout()">退出登录</button>
                </div>

                <!-- 看板数据 -->
                <div class="dashboard">
                    <div class="dash-card">
                        <div class="dash-label">词库单词总数</div>
                        <div class="dash-num" id="stat-total">0 词</div>
                    </div>
                    <div class="dash-card">
                        <div class="dash-label">已编织进网(熟练)</div>
                        <div class="dash-num" id="stat-mastered" style="color:#10b981;">0 词</div>
                    </div>
                    <div class="dash-card">
                        <div class="dash-label">今日剩余任务</div>
                        <div class="dash-num" id="stat-today" style="color:#d97706;">0 词</div>
                    </div>
                    <div class="dash-card">
                        <div class="dash-label">知识网无漏率</div>
                        <div class="dash-num" id="stat-coverage" style="color:#2563eb;">0%</div>
                    </div>
                </div>

                <!-- 导航选项卡 -->
                <div class="nav-tabs">
                    <button class="tab-btn active" onclick="switchTab('task-tab', this); loadTaskOverview();">📋 今日任务总览</button>
                    <button class="tab-btn" onclick="switchTab('review-tab', this); loadTodayWords();">🧠 艾宾浩斯记忆卡</button>
                    <button class="tab-btn" onclick="switchTab('upload-tab', this)">📤 导入新单词/短语</button>
                    <button class="tab-btn" onclick="switchTab('guide-tab', this)">📖 系统使用说明</button>
                    <button class="tab-btn" onclick="switchTab('tree-tab', this); renderTreeChart();">🕸️ 知识织网看板</button>
                </div>

                <!-- 板块 1: 今日任务总览与管理 -->
                <div id="task-tab" class="card">
                    <h3 style="margin-top:0;">📋 今日背诵任务清单与管理</h3>
                    <p style="font-size:13px; color:#64748b;">在此处查看今天需要完成的总词汇量。若遇到已完全掌握或无需背诵的单词，可直接点击“删除”。</p>
                    <table class="task-table">
                        <thead>
                            <tr>
                                <th>单词 / 短语</th>
                                <th>音标</th>
                                <th>中文释义与短语</th>
                                <th>复习阶段</th>
                                <th>操作</th>
                            </tr>
                        </thead>
                        <tbody id="task-list-body">
                            <tr><td colspan="5" style="text-align:center;">加载中...</td></tr>
                        </tbody>
                    </table>
                </div>

                <!-- 板块 2: 艾宾浩斯复习卡片 -->
                <div id="review-tab" class="card" style="display:none;">
                    <div id="word-list">加载中...</div>
                </div>

                <!-- 板块 3: 导入新词区 -->
                <div id="upload-tab" class="card" style="display:none;">
                    <h3 style="margin-top:0;">📤 自主上传与批量导入</h3>
                    <div class="upload-box">
                        <label class="file-label" for="file-input">📁 选择文件 (Word/PDF/图片/TXT)</label>
                        <input type="file" id="file-input" onchange="uploadFile()" accept=".docx,.pdf,.png,.jpg,.jpeg,.txt">
                        <div id="file-name" style="margin-top:8px; font-size:12px; color:#64748b;">支持拖拽或直接选择文件</div>
                    </div>
                    <hr style="border:none; border-top:1px solid #e2e8f0; margin:20px 0;">
                    <h4>✍️ 或手动粘贴文本：</h4>
                    <textarea id="manual-text" rows="5" style="width:100%; padding:10px; border-radius:6px; border:1px solid #cbd5e1; font-family:inherit;" placeholder="格式示例：&#10;depend /dɪˈpend/ v. 依靠 (短语：depend on)"></textarea>
                    <button class="btn btn-good" style="margin-top:10px; width:100%;" onclick="submitManualText()">批量导入</button>
                </div>

                <!-- 板块 4: 系统使用说明 -->
                <div id="guide-tab" class="card" style="display:none;">
                    <h3 style="margin-top:0;">📖 系统使用说明与指南</h3>
                    <div style="line-height:1.7; font-size:14px; color:#334155;">
                        <h4>1. 注册与数据保存</h4>
                        <p>系统为每位学生建立独立账号，所有单词导入记录、背诵进度和消除的漏洞都会<b>实时保存在云端</b>。下次登录可随时恢复背诵。</p>

                        <h4>2. 今日任务总览与管理</h4>
                        <p>点击顶部<b>“📋 今日任务总览”</b>，系统会列出今日符合艾宾浩斯遗忘曲线需要复习的所有单词总量。如果遇到已经非常熟练的词，可以点击<b>“删除词汇”</b>将其从任务清单中移出。</p>

                        <h4>3. 艾宾浩斯卡片复习机制</h4>
                        <p>进入<b>“🧠 艾宾浩斯记忆卡”</b>，根据提示进行回想：</p>
                        <ul>
                            <li><b>❌ 没记住：</b>重新加入循环，系统会在近期再次提示复习；</li>
                            <li><b>👍 记住了 (+1)：</b>顺延至下一个艾宾浩斯记忆周期（1天、2天、4天、7天、15天、30天）；</li>
                            <li><b>⚡ 太简单：</b>跨阶段快速晋级，加速编织进知识网。</li>
                        </ul>

                        <h4>4. 扩充词库（上传文件/粘贴）</h4>
                        <p>支持 Word (.docx)、PDF、图片 (支持文字识别) 和 TXT 格式文件。系统会自动解析提取单词、音标与中文短语搭配。</p>
                    </div>
                </div>

                <!-- 板块 5: 树状知识网看板区 -->
                <div id="tree-tab" class="card" style="display:none;">
                    <h3 style="margin-top:0;">🕸️ 中考英语无漏知识树</h3>
                    <div id="tree-chart"></div>
                </div>
            </div>
        </div>

        <script>
            let currentUser = localStorage.getItem('username');
            let isRegisterMode = false;

            function showToast(msg) {
                const t = document.getElementById('toast');
                t.innerText = msg;
                t.style.display = 'block';
                setTimeout(() => { t.style.display = 'none'; }, 3000);
            }

            function toggleAuthMode() {
                isRegisterMode = !isRegisterMode;
                document.getElementById('auth-title').innerText = isRegisterMode ? '📝 学生账号注册' : '🔐 学生账号登录';
                document.getElementById('auth-btn').innerText = isRegisterMode ? '注 册' : '登 录';
                document.getElementById('auth-toggle-text').innerText = isRegisterMode ? '已有账号？' : '还没有账号？';
                document.getElementById('auth-toggle-btn').innerText = isRegisterMode ? '立即登录' : '立即注册账号';
            }

            async function handleAuth() {
                const u = document.getElementById('username').value.trim();
                const p = document.getElementById('password').value.trim();
                if(!u || !p) return alert('请输入用户名和密码');

                const endpoint = isRegisterMode ? '/api/register' : '/api/login';
                const res = await fetch(endpoint, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ username: u, password: p })
                });
                const data = await res.json();
                if(res.ok) {
                    showToast(data.message);
                    localStorage.setItem('username', u);
                    currentUser = u;
                    checkAuth();
                } else {
                    alert(data.detail || '操作失败');
                }
            }

            function logout() {
                localStorage.removeItem('username');
                currentUser = null;
                checkAuth();
            }

            function checkAuth() {
                if(currentUser) {
                    document.getElementById('auth-section').style.display = 'none';
                    document.getElementById('app-section').style.display = 'block';
                    document.getElementById('current-user-display').innerText = currentUser;
                    loadTaskOverview();
                } else {
                    document.getElementById('auth-section').style.display = 'block';
                    document.getElementById('app-section').style.display = 'none';
                }
            }

            function switchTab(tabId, btn) {
                ['task-tab', 'review-tab', 'upload-tab', 'guide-tab', 'tree-tab'].forEach(id => {
                    document.getElementById(id).style.display = id === tabId ? 'block' : 'none';
                });
                document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }

            async function loadDashboard() {
                const res = await fetch(`/api/stats?username=${currentUser}`);
                const data = await res.json();
                document.getElementById('stat-total').innerText = data.total_words + ' 词';
                document.getElementById('stat-mastered').innerText = data.mastered_words + ' 词';
                document.getElementById('stat-today').innerText = data.today_due + ' 词';
                document.getElementById('stat-coverage').innerText = data.coverage_rate + '%';
            }

            // 加载今日任务总览
            async function loadTaskOverview() {
                await loadDashboard();
                const res = await fetch(`/api/words/today?username=${currentUser}`);
                const words = await res.json();
                
                const tbody = document.getElementById('task-list-body');
                if(words.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center; color:#10b981;">🎉 今日暂无待复习的单词任务！</td></tr>';
                    return;
                }

                let html = '';
                words.forEach(w => {
                    html += `
                        <tr>
                            <td><b>${w.word}</b></td>
                            <td>${w.phonetic || '-'}</td>
                            <td>${w.meaning} ${w.collocations ? `<br><small style="color:#be185d;">${w.collocations}</small>` : ''}</td>
                            <td><span class="tag">阶段 ${w.review_stage}</span></td>
                            <td><button class="del-btn" onclick="deleteWord(${w.id})">删除</button></td>
                        </tr>
                    `;
                });
                tbody.innerHTML = html;
            }

            async function deleteWord(wordId) {
                if(!confirm('确定要从个人词库中删除该单词吗？')) return;
                const res = await fetch(`/api/words/${wordId}?username=${currentUser}`, { method: 'DELETE' });
                const data = await res.json();
                showToast(data.message);
                loadTaskOverview();
            }

            async function loadTodayWords() {
                await loadDashboard();
                const res = await fetch(`/api/words/today?username=${currentUser}`);
                const words = await res.json();
                
                if (words.length === 0) {
                    document.getElementById('word-list').innerHTML = `
                        <div style="text-align:center; padding:30px;">
                            <h3 style="color:#10b981;">🎉 今日知识网漏洞修补已全部完成！</h3>
                        </div>`;
                    return;
                }

                let html = '';
                words.forEach(w => {
                    html += `
                        <div id="word-card-${w.id}">
                            <span class="tag">📌 分类：[${w.category_pos}] · [${w.category_topic}]</span>
                            <div>
                                <span class="word-title">${w.word}</span>
                                <span class="phonetic">${w.phonetic || ''}</span>
                            </div>
                            <div class="meaning">${w.meaning}</div>
                            ${w.collocations ? `<div class="box box-phrase"><div class="box-title">🔗 固定搭配与短语</div><div>${w.collocations}</div></div>` : ''}
                            <div class="btn-group">
                                <button class="btn btn-wrong" onclick="review(${w.id}, ${w.review_stage}, 'wrong')">❌ 没记住</button>
                                <button class="btn btn-good" onclick="review(${w.id}, ${w.review_stage}, 'good')">👍 记住了 (+1)</button>
                                <button class="btn btn-easy" onclick="review(${w.id}, ${w.review_stage}, 'easy')">⚡ 太简单 (跳级)</button>
                            </div>
                        </div>
                    `;
                });
                document.getElementById('word-list').innerHTML = html;
            }

            async function review(id, currentStage, performance) {
                const res = await fetch(`/api/words/${id}/review?username=${currentUser}`, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ current_stage: currentStage, performance: performance })
                });
                const data = await res.json();
                showToast(data.encouragement);
                loadTodayWords();
            }

            async function uploadFile() {
                const fileInput = document.getElementById('file-input');
                if (fileInput.files.length === 0) return;
                const formData = new FormData();
                formData.append('file', fileInput.files[0]);

                const res = await fetch(`/api/words/upload-file?username=${currentUser}`, { method: 'POST', body: formData });
                const data = await res.json();
                showToast(data.message);
                loadTaskOverview();
            }

            async function submitManualText() {
                const text = document.getElementById('manual-text').value;
                if(!text.trim()) return alert('请输入文本');
                const formData = new FormData();
                formData.append('text', text);

                const res = await fetch(`/api/words/upload-text?username=${currentUser}`, { method: 'POST', body: formData });
                const data = await res.json();
                showToast(data.message);
                document.getElementById('manual-text').value = '';
                loadTaskOverview();
            }

            async function renderTreeChart() {
                const res = await fetch(`/api/words/tree?username=${currentUser}`);
                const treeData = await res.json();
                const myChart = echarts.init(document.getElementById('tree-chart'));
                myChart.setOption({
                    tooltip: { trigger: 'item' },
                    series: [{ type: 'tree', data: [treeData], top: '5%', left: '15%', bottom: '5%', right: '20%', symbolSize: 10, expandAndCollapse: true }]
                });
            }

            checkAuth();
        </script>
    </body>
    </html>
    """

# ---- 用户注册与登录 API ----

class AuthSchema(BaseModel):
    username: str
    password: str

@app.post("/api/register")
def register(auth: AuthSchema):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO users (username, password) VALUES (?, ?)", (auth.username, auth.password))
        user_id = cursor.lastrowid
        
        # 注册成功后，为新用户初始化预置考纲示例词
        today_str = datetime.now().strftime('%Y-%m-%d')
        sample_words = [
            (user_id, "hardly", "/ˈhɑːdli/", "adv. 几乎不；几乎没有", "频度与习惯", "副词 (Adv)", "hardly ever (几乎很少)；hardly any (几乎没有)", today_str, 1),
            (user_id, "necessary", "/ˈnesəsəri/", "adj. 必要的；必需的", "生活与健康", "形容词 (Adj)", "it is necessary for sb. to do sth. (做某事是必要的)", today_str, 1)
        ]
        cursor.executemany('''
        INSERT INTO vocabulary (user_id, word, phonetic, meaning, category_topic, category_pos, collocations, next_review_date, is_learned)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', sample_words)
        
        conn.commit()
        return {"message": "🎉 注册成功！已为您初始化专属考纲词库。"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="该用户名已被占用，请更换。")
    finally:
        conn.close()

@app.post("/api/login")
def login(auth: AuthSchema):
    conn = get_db()
    cursor = conn.cursor()
    user = cursor.execute("SELECT * FROM users WHERE username = ? AND password = ?", (auth.username, auth.password)).fetchone()
    conn.close()
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误。")
    return {"message": f"欢迎回来，{auth.username}！"}

def get_user_id(username: str, conn):
    user = conn.cursor().execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if not user:
        raise HTTPException(status_code=404, detail="未找到当前用户，请重新登录。")
    return user[0]

# ---- 多用户数据隔离 API ----

@app.get("/api/stats")
def get_stats(username: str):
    conn = get_db()
    user_id = get_user_id(username, conn)
    cursor = conn.cursor()
    today_str = datetime.now().strftime('%Y-%m-%d')
    
    total = cursor.execute("SELECT COUNT(*) FROM vocabulary WHERE user_id = ?", (user_id,)).fetchone()[0]
    mastered = cursor.execute("SELECT COUNT(*) FROM vocabulary WHERE user_id = ? AND review_stage >= 3", (user_id,)).fetchone()[0]
    today_due = cursor.execute("SELECT COUNT(*) FROM vocabulary WHERE user_id = ? AND next_review_date <= ?", (user_id, today_str)).fetchone()[0]
    coverage = round((mastered / total * 100), 1) if total > 0 else 0.0
    conn.close()
    return {"total_words": total, "mastered_words": mastered, "today_due": today_due, "coverage_rate": coverage}

@app.get("/api/words/today")
def get_today_words(username: str):
    conn = get_db()
    user_id = get_user_id(username, conn)
    today_str = datetime.now().strftime('%Y-%m-%d')
    words = conn.cursor().execute("SELECT * FROM vocabulary WHERE user_id = ? AND next_review_date <= ? ORDER BY review_stage ASC", (user_id, today_str)).fetchall()
    conn.close()
    return [dict(w) for w in words]

@app.delete("/api/words/{word_id}")
def delete_word(word_id: int, username: str):
    conn = get_db()
    user_id = get_user_id(username, conn)
    conn.cursor().execute("DELETE FROM vocabulary WHERE id = ? AND user_id = ?", (word_id, user_id))
    conn.commit()
    conn.close()
    return {"message": "🗑️ 已成功从词库中删除该单词！"}

@app.post("/api/words/upload-file")
async def upload_file(username: str, file: UploadFile = File(...)):
    contents = await file.read()
    extracted_text = extract_text_from_file(contents, file.filename)
    parsed_words = parse_words_from_text(extracted_text)
    if not parsed_words:
        return {"message": "⚠️ 未解出符合格式的单词，请检查文件。"}
    
    conn = get_db()
    user_id = get_user_id(username, conn)
    cursor = conn.cursor()
    today_str = datetime.now().strftime('%Y-%m-%d')
    count = 0
    
    for word, phonetic, meaning, collocations in parsed_words:
        cursor.execute('''
        INSERT INTO vocabulary (user_id, word, phonetic, meaning, collocations, source_label, review_stage, next_review_date, is_learned)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?, 1)
        ''', (user_id, word, phonetic, meaning, collocations, f"上传: {file.filename[:10]}", today_str))
        count += 1
        
    conn.commit()
    conn.close()
    return {"message": f"🎉 成功为 {username} 导入 {count} 个新单词与短语！"}

@app.post("/api/words/upload-text")
async def upload_text(username: str, text: str = Form(...)):
    parsed_words = parse_words_from_text(text)
    if not parsed_words:
        return {"message": "⚠️ 未能解析出有效单词或短语。"}
    
    conn = get_db()
    user_id = get_user_id(username, conn)
    cursor = conn.cursor()
    today_str = datetime.now().strftime('%Y-%m-%d')
    count = 0
    
    for word, phonetic, meaning, collocations in parsed_words:
        cursor.execute('''
        INSERT INTO vocabulary (user_id, word, phonetic, meaning, collocations, source_label, review_stage, next_review_date, is_learned)
        VALUES (?, ?, ?, ?, ?, '手动粘贴导入', 0, ?, 1)
        ''', (user_id, word, phonetic, meaning, collocations, today_str))
        count += 1
        
    conn.commit()
    conn.close()
    return {"message": f"🎉 成功添加 {count} 个单词与短语！"}

class ReviewAction(BaseModel):
    current_stage: int
    performance: str

@app.post("/api/words/{word_id}/review")
def process_review(word_id: int, username: str, action: ReviewAction):
    conn = get_db()
    user_id = get_user_id(username, conn)
    cursor = conn.cursor()
    
    new_stage = action.current_stage + 2 if action.performance == 'easy' else (action.current_stage + 1 if action.performance == 'good' else 0)
    target_idx = min(new_stage, len(EBBINGHAUS_INTERVALS) - 1)
    next_date = (datetime.now() + timedelta(days=EBBINGHAUS_INTERVALS[target_idx])).strftime('%Y-%m-%d')
    
    cursor.execute("UPDATE vocabulary SET review_stage = ?, next_review_date = ? WHERE id = ? AND user_id = ?", (new_stage, next_date, word_id, user_id))
    conn.commit()
    conn.close()
    return {"message": "Success", "encouragement": random.choice(ENCOURAGEMENTS)}

@app.get("/api/words/tree")
def get_tree(username: str):
    conn = get_db()
    user_id = get_user_id(username, conn)
    words = conn.cursor().execute("SELECT * FROM vocabulary WHERE user_id = ?", (user_id,)).fetchall()
    conn.close()
    
    tree = {"name": f"{username} 的知识网", "children": [{"name": "语法词性", "children": []}, {"name": "话题网络", "children": []}]}
    pos_map, topic_map = {}, {}

    for w in words:
        item = dict(w)
        status = " (熟练)" if item["review_stage"] >= 3 else " (巩固中)"
        node_data = {"name": f"{item['word']}: {item['meaning']}{status}"}
        pos_map.setdefault(item.get("category_pos", "未分类"), []).append(node_data)
        topic_map.setdefault(item.get("category_topic", "未分类"), []).append(node_data)

    for pos, nodes in pos_map.items():
        tree["children"][0]["children"].append({"name": pos, "children": nodes})
    for topic, nodes in topic_map.items():
        tree["children"][1]["children"].append({"name": topic, "children": nodes})

    return tree