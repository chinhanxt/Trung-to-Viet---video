#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import subprocess
import json
import webbrowser
from pathlib import Path
import shutil

PROJECT_ROOT = Path(__file__).resolve().parent

def get_dir_size(path: Path) -> int:
    """Calculate total size of a directory in bytes."""
    total = 0
    if not path.exists():
        return 0
    try:
        for entry in os.scandir(path):
            if entry.is_file(follow_symlinks=False):
                total += entry.stat().st_size
            elif entry.is_dir(follow_symlinks=False):
                total += get_dir_size(Path(entry.path))
    except Exception:
        pass
    return total

def format_size(size_bytes: int) -> str:
    """Format bytes to human readable format."""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} TB"

def check_command(cmd: str) -> tuple[bool, str]:
    """Check if a shell command exists and return its version/status."""
    try:
        res = subprocess.run([cmd, "--version" if cmd != "ffmpeg" else "-version"], 
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3)
        if res.returncode == 0:
            first_line = res.stdout.split('\n')[0]
            return True, first_line
        else:
            return False, "Not working properly"
    except FileNotFoundError:
        return False, "Not installed / Not in PATH"
    except Exception as e:
        return False, f"Error: {str(e)}"

def check_python_packages(venv_path: Path, requirements_file: Path) -> list[dict]:
    """Check which requirements are installed in the venv."""
    packages_status = []
    if not requirements_file.exists():
        return []
    
    # Read requirements
    reqs = []
    with open(requirements_file, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            reqs.append(line)
            
    # Determine python executable inside venv
    python_exe = venv_path / "bin" / "python"
    if sys.platform == "win32":
        python_exe = venv_path / "Scripts" / "python.exe"
        
    venv_exists = python_exe.exists()
    
    for req in reqs:
        # Simple parsing for display name
        display_name = req
        package_name = req
        is_editable = False
        
        if req.startswith('-e '):
            is_editable = True
            package_name = req.split('/')[-1]
            display_name = f"Editable: {package_name}"
        else:
            # strip version specifiers
            for op in ['>=', '<=', '==', '>', '<']:
                if op in req:
                    package_name = req.split(op)[0].strip()
                    break
        
        status = "Unknown"
        installed_version = ""
        
        if not venv_exists:
            status = "Missing VENV"
        else:
            if is_editable:
                # Check path existence
                local_path = PROJECT_ROOT / req.replace('-e ', '').strip()
                if local_path.exists():
                    status = "Installed (Local path exists)"
                else:
                    status = "Missing local source"
            else:
                try:
                    # Run import check
                    # Map some package names to import names if necessary
                    import_name = package_name.replace('-', '_')
                    # Special cases
                    if import_name == "opencv_python":
                        import_name = "cv2"
                    elif import_name == "paddleocr":
                        import_name = "paddleocr"
                    elif import_name == "faster_whisper":
                        import_name = "faster_whisper"
                    elif import_name == "deep_translator":
                        import_name = "deep_translator"
                    elif import_name == "PySide6":
                        import_name = "PySide6"
                    
                    cmd = [str(python_exe), "-c", f"import {import_name}; print({import_name}.__version__ if hasattr({import_name}, '__version__') else 'Installed')"]
                    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5)
                    if res.returncode == 0:
                        status = "Installed"
                        installed_version = res.stdout.strip()
                    else:
                        status = "Not Installed"
                except Exception:
                    status = "Not Installed"
                    
        packages_status.append({
            "requirement": req,
            "name": package_name,
            "display": display_name,
            "status": status,
            "version": installed_version,
            "ok": status in ["Installed", "Installed (Local path exists)"]
        })
        
    return packages_status

def scan_assets() -> dict:
    """Scan models, submodules and configurations."""
    results = {}
    
    # 1. Kokoro-Vietnamese-main
    kokoro_dir = PROJECT_ROOT / "Kokoro-Vietnamese-main"
    results["kokoro_submodule"] = {
        "path": "Kokoro-Vietnamese-main/",
        "exists": kokoro_dir.exists() and any(kokoro_dir.iterdir() if kokoro_dir.is_dir() else []),
        "size": get_dir_size(kokoro_dir)
    }
    
    # 2. RVC Voice files
    rvc_dir = PROJECT_ROOT / "RVC"
    rvc_files = []
    if rvc_dir.exists() and rvc_dir.is_dir():
        for f in rvc_dir.glob("*"):
            if f.suffix in ['.pth', '.index']:
                rvc_files.append({
                    "name": f.name,
                    "size": f.stat().st_size,
                    "formatted_size": format_size(f.stat().st_size),
                    "type": "Weights (.pth)" if f.suffix == '.pth' else "Index (.index)"
                })
    results["rvc_assets"] = {
        "path": "RVC/",
        "exists": len(rvc_files) > 0,
        "files": rvc_files,
        "size": get_dir_size(rvc_dir)
    }
    
    # 3. Models directory
    models_dir = PROJECT_ROOT / "models"
    models_structure = []
    if models_dir.exists() and models_dir.is_dir():
        for item in models_dir.rglob("*"):
            if item.is_file() and item.name != "README.md":
                models_structure.append({
                    "rel_path": str(item.relative_to(PROJECT_ROOT)),
                    "size": item.stat().st_size,
                    "formatted_size": format_size(item.stat().st_size)
                })
    results["models_assets"] = {
        "path": "models/",
        "exists": len(models_structure) > 0,
        "files": models_structure,
        "size": get_dir_size(models_dir)
    }
    
    # 4. Config files
    config_file = PROJECT_ROOT / "config.json"
    example_config = PROJECT_ROOT / "config.example.json"
    results["configs"] = {
        "config_json": {"exists": config_file.exists(), "path": "config.json"},
        "config_example_json": {"exists": example_config.exists(), "path": "config.example.json"}
    }
    
    return results

def main():
    print("====================================================")
    print("🚀 ĐANG QUÉT CÁC CÔNG NGHỆ & TÀI NGUYÊN TRONG DỰ ÁN...")
    print("====================================================")
    
    # Check System tools
    git_ok, git_ver = check_command("git")
    ffmpeg_ok, ffmpeg_ver = check_command("ffmpeg")
    python_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    python_ok = sys.version_info >= (3, 10)
    
    # Check Venv
    venv_path = PROJECT_ROOT / ".venv"
    venv_exists = venv_path.exists()
    venv_size = get_dir_size(venv_path) if venv_exists else 0
    
    # Check Python Packages
    req_file = PROJECT_ROOT / "backend" / "requirements-kokoro.txt"
    packages = check_python_packages(venv_path, req_file)
    
    # Scan Assets & Directories
    assets = scan_assets()
    
    # Check Temporary folders size
    tmp_size = get_dir_size(PROJECT_ROOT / "tmp")
    cache_size = get_dir_size(PROJECT_ROOT / "cache")
    output_size = get_dir_size(PROJECT_ROOT / "output")
    total_cleanup_savings = venv_size + tmp_size + cache_size + output_size + assets["rvc_assets"]["size"] + assets["models_assets"]["size"]
    
    # Build System State data object for HTML frontend
    system_data = {
        "python": {"ok": python_ok, "version": python_ver},
        "git": {"ok": git_ok, "version": git_ver},
        "ffmpeg": {"ok": ffmpeg_ok, "version": ffmpeg_ver},
        "venv": {"exists": venv_exists, "size": format_size(venv_size)},
        "packages": packages,
        "assets": assets,
        "cleanup": {
            "venv": format_size(venv_size),
            "tmp": format_size(tmp_size),
            "cache": format_size(cache_size),
            "output": format_size(output_size),
            "total_savings": format_size(total_cleanup_savings)
        }
    }
    
    # Generate HTML content
    html_template = """<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AI Dubbing - Dependency Checker</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-color: #0b0f19;
            --card-bg: rgba(255, 255, 255, 0.03);
            --card-border: rgba(255, 255, 255, 0.08);
            --text-main: #f3f4f6;
            --text-muted: #9ca3af;
            --primary: #6366f1;
            --primary-glow: rgba(99, 102, 241, 0.5);
            --success: #10b981;
            --success-glow: rgba(16, 185, 129, 0.3);
            --warning: #f59e0b;
            --warning-glow: rgba(245, 158, 11, 0.3);
            --danger: #ef4444;
            --danger-glow: rgba(239, 68, 68, 0.3);
            --font-main: 'Outfit', sans-serif;
            --font-mono: 'JetBrains Mono', monospace;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            scrollbar-width: thin;
            scrollbar-color: rgba(255, 255, 255, 0.2) transparent;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-main);
            font-family: var(--font-main);
            min-height: 100vh;
            overflow-x: hidden;
            background-image: 
                radial-gradient(circle at 10% 20%, rgba(99, 102, 241, 0.15) 0%, transparent 40%),
                radial-gradient(circle at 90% 80%, rgba(16, 185, 129, 0.1) 0%, transparent 45%);
            background-attachment: fixed;
            padding: 2rem 1rem;
        }

        .container {
            max-width: 1200px;
            margin: 0 auto;
        }

        header {
            text-align: center;
            margin-bottom: 3rem;
            position: relative;
        }

        header h1 {
            font-size: 3rem;
            font-weight: 800;
            letter-spacing: -0.05em;
            background: linear-gradient(135deg, #fff 30%, #a5b4fc 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 0.5rem;
        }

        header p {
            color: var(--text-muted);
            font-size: 1.1rem;
            font-weight: 400;
        }

        .badge {
            display: inline-block;
            padding: 0.35rem 0.75rem;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }

        .badge-success {
            background-color: rgba(16, 185, 129, 0.15);
            color: var(--success);
            border: 1px solid rgba(16, 185, 129, 0.3);
            box-shadow: 0 0 15px var(--success-glow);
        }

        .badge-warning {
            background-color: rgba(245, 158, 11, 0.15);
            color: var(--warning);
            border: 1px solid rgba(245, 158, 11, 0.3);
            box-shadow: 0 0 15px var(--warning-glow);
        }

        .badge-danger {
            background-color: rgba(239, 68, 68, 0.15);
            color: var(--danger);
            border: 1px solid rgba(239, 68, 68, 0.3);
            box-shadow: 0 0 15px var(--danger-glow);
        }

        /* Dashboard Grid */
        .grid {
            display: grid;
            grid-template-columns: repeat(12, 1fr);
            gap: 1.5rem;
            margin-bottom: 2rem;
        }

        .col-4 { grid-column: span 4; }
        .col-6 { grid-column: span 6; }
        .col-8 { grid-column: span 8; }
        .col-12 { grid-column: span 12; }

        @media (max-width: 900px) {
            .col-4, .col-6, .col-8, .col-12 {
                grid-column: span 12;
            }
        }

        /* Glassmorphism Card */
        .card {
            background: var(--card-bg);
            border: 1px solid var(--card-border);
            border-radius: 1.25rem;
            padding: 1.5rem;
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.3);
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
            position: relative;
            overflow: hidden;
        }

        .card:hover {
            border-color: rgba(255, 255, 255, 0.15);
            transform: translateY(-2px);
        }

        .card-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 1.25rem;
            border-bottom: 1px solid rgba(255, 255, 255, 0.05);
            padding-bottom: 0.75rem;
        }

        .card-title {
            font-size: 1.25rem;
            font-weight: 700;
            color: #fff;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        /* Tool status list */
        .status-list {
            display: flex;
            flex-direction: column;
            gap: 1rem;
        }

        .status-item {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 0.75rem 1rem;
            background: rgba(255, 255, 255, 0.02);
            border-radius: 0.75rem;
            border: 1px solid rgba(255, 255, 255, 0.03);
        }

        .item-info h4 {
            font-size: 0.95rem;
            font-weight: 600;
            color: #fff;
        }

        .item-info p {
            font-size: 0.8rem;
            color: var(--text-muted);
            font-family: var(--font-mono);
            margin-top: 0.15rem;
        }

        /* Package table */
        .packages-container {
            max-height: 380px;
            overflow-y: auto;
            padding-right: 0.5rem;
        }

        .package-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 0.6rem 0.8rem;
            border-bottom: 1px solid rgba(255, 255, 255, 0.03);
        }

        .package-row:last-child {
            border-bottom: none;
        }

        .package-name {
            font-family: var(--font-mono);
            font-size: 0.85rem;
            color: #c7d2fe;
        }

        /* Floating Trigger Button */
        .floating-action {
            position: fixed;
            bottom: 2rem;
            right: 2rem;
            z-index: 100;
        }

        .btn-glow {
            background: linear-gradient(135deg, var(--primary) 0%, #4f46e5 100%);
            color: #fff;
            border: none;
            padding: 1rem 2rem;
            border-radius: 9999px;
            font-family: var(--font-main);
            font-weight: 700;
            font-size: 1rem;
            cursor: pointer;
            box-shadow: 0 4px 20px var(--primary-glow);
            transition: all 0.3s ease;
            display: flex;
            align-items: center;
            gap: 0.75rem;
            border: 1px solid rgba(255, 255, 255, 0.1);
        }

        .btn-glow:hover {
            transform: scale(1.05) translateY(-3px);
            box-shadow: 0 8px 25px var(--primary-glow);
        }

        /* Floating Modal (Màn hình nổi) */
        .modal {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(11, 15, 25, 0.8);
            backdrop-filter: blur(12px);
            -webkit-backdrop-filter: blur(12px);
            display: flex;
            justify-content: center;
            align-items: center;
            z-index: 1000;
            opacity: 0;
            pointer-events: none;
            transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
        }

        .modal.active {
            opacity: 1;
            pointer-events: all;
        }

        .modal-content {
            background: rgba(18, 24, 38, 0.95);
            border: 1px solid rgba(255, 255, 255, 0.1);
            width: 90%;
            max-width: 800px;
            max-height: 85vh;
            border-radius: 1.5rem;
            padding: 2rem;
            overflow-y: auto;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5);
            transform: scale(0.9) translateY(20px);
            transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
            position: relative;
        }

        .modal.active .modal-content {
            transform: scale(1) translateY(0);
        }

        .modal-close {
            position: absolute;
            top: 1.5rem;
            right: 1.5rem;
            background: rgba(255, 255, 255, 0.05);
            border: none;
            color: var(--text-muted);
            width: 2.2rem;
            height: 2.2rem;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .modal-close:hover {
            background: rgba(255, 255, 255, 0.1);
            color: #fff;
        }

        .modal-header {
            margin-bottom: 1.5rem;
        }

        .modal-header h2 {
            font-size: 1.75rem;
            font-weight: 800;
            background: linear-gradient(135deg, #fff 0%, #818cf8 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        .modal-header p {
            color: var(--text-muted);
            margin-top: 0.25rem;
        }

        /* Config Form in Modal */
        .form-group {
            margin-bottom: 1.25rem;
        }

        .form-label {
            display: block;
            font-size: 0.9rem;
            font-weight: 600;
            margin-bottom: 0.5rem;
            color: #fff;
        }

        .select-input {
            width: 100%;
            padding: 0.75rem 1rem;
            background: rgba(0, 0, 0, 0.3);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-radius: 0.75rem;
            color: #fff;
            font-family: var(--font-main);
            outline: none;
            transition: border-color 0.2s;
        }

        .select-input:focus {
            border-color: var(--primary);
        }

        /* Action Buttons */
        .btn {
            display: inline-flex;
            align-items: center;
            gap: 0.5rem;
            padding: 0.6rem 1.25rem;
            border-radius: 0.75rem;
            font-weight: 600;
            font-family: var(--font-main);
            cursor: pointer;
            transition: all 0.2s ease;
            text-decoration: none;
            font-size: 0.9rem;
        }

        .btn-primary {
            background: var(--primary);
            color: #fff;
            border: none;
        }

        .btn-primary:hover {
            background: #4f46e5;
        }

        .btn-secondary {
            background: rgba(255, 255, 255, 0.05);
            color: var(--text-main);
            border: 1px solid rgba(255, 255, 255, 0.1);
        }

        .btn-secondary:hover {
            background: rgba(255, 255, 255, 0.1);
        }

        /* Code block wrapper */
        .code-block {
            background: #060913;
            border: 1px solid rgba(255, 255, 255, 0.05);
            border-radius: 0.75rem;
            padding: 1rem;
            font-family: var(--font-mono);
            font-size: 0.85rem;
            position: relative;
            margin-top: 0.5rem;
            overflow-x: auto;
            color: #cbd5e1;
        }

        .btn-copy {
            position: absolute;
            top: 0.5rem;
            right: 0.5rem;
            padding: 0.25rem 0.5rem;
            font-size: 0.75rem;
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.1);
            color: var(--text-muted);
            border-radius: 0.4rem;
            cursor: pointer;
        }

        .btn-copy:hover {
            background: rgba(255, 255, 255, 0.1);
            color: #fff;
        }

        /* Tabs inside Modal */
        .tabs {
            display: flex;
            border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            margin-bottom: 1.5rem;
            gap: 1.5rem;
        }

        .tab-btn {
            background: none;
            border: none;
            color: var(--text-muted);
            padding: 0.75rem 0.25rem;
            font-family: var(--font-main);
            font-size: 0.95rem;
            font-weight: 600;
            cursor: pointer;
            position: relative;
            transition: color 0.2s;
        }

        .tab-btn:hover {
            color: #fff;
        }

        .tab-btn.active {
            color: var(--primary);
        }

        .tab-btn.active::after {
            content: '';
            position: absolute;
            bottom: -1px;
            left: 0;
            width: 100%;
            height: 2px;
            background-color: var(--primary);
            box-shadow: 0 0 10px var(--primary-glow);
        }

        .tab-content {
            display: none;
        }

        .tab-content.active {
            display: block;
        }

        /* Circular progress info */
        .flex-center {
            display: flex;
            align-items: center;
            justify-content: center;
        }

        .asset-list {
            list-style: none;
            display: flex;
            flex-direction: column;
            gap: 0.75rem;
        }

        .asset-item {
            padding: 0.75rem;
            background: rgba(255, 255, 255, 0.02);
            border-radius: 0.5rem;
            border: 1px solid rgba(255, 255, 255, 0.05);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .asset-name {
            font-size: 0.9rem;
            font-weight: 500;
            color: #fff;
        }

        .asset-meta {
            font-size: 0.8rem;
            color: var(--text-muted);
        }

        .toast {
            position: fixed;
            bottom: 2rem;
            left: 50%;
            transform: translateX(-50%) translateY(100px);
            background: var(--success);
            color: #fff;
            padding: 0.75rem 1.5rem;
            border-radius: 9999px;
            font-weight: 600;
            box-shadow: 0 10px 25px rgba(16, 185, 129, 0.4);
            z-index: 2000;
            opacity: 0;
            transition: all 0.3s cubic-bezier(0.175, 0.885, 0.32, 1.275);
        }

        .toast.show {
            transform: translateX(-50%) translateY(0);
            opacity: 1;
        }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <span class="badge badge-success" style="margin-bottom: 0.75rem;">Pre-flight Check</span>
            <h1>AI DUBBING ENVIRONMENT CHECKER</h1>
            <p>Kiểm tra các công nghệ cần thiết trước khi đẩy mã nguồn lên GitHub & xóa thư mục cục bộ.</p>
        </header>

        <div class="grid">
            <!-- Cột trái: Công cụ hệ thống -->
            <div class="card col-4">
                <div class="card-header">
                    <div class="card-title">⚙️ Công Cụ Hệ Thống</div>
                </div>
                <div class="status-list">
                    <div class="status-item">
                        <div class="item-info">
                            <h4>Python Core</h4>
                            <p>Yêu cầu >= 3.10</p>
                        </div>
                        <span id="py-status" class="badge">Checking</span>
                    </div>
                    <div class="status-item">
                        <div class="item-info">
                            <h4>FFmpeg CLI</h4>
                            <p>Xử lý âm thanh & video</p>
                        </div>
                        <span id="ffmpeg-status" class="badge">Checking</span>
                    </div>
                    <div class="status-item">
                        <div class="item-info">
                            <h4>Git CLI</h4>
                            <p>Đẩy source code lên repo</p>
                        </div>
                        <span id="git-status" class="badge">Checking</span>
                    </div>
                </div>
            </div>

            <!-- Cột giữa: Thư viện Python -->
            <div class="card col-4">
                <div class="card-header">
                    <div class="card-title">📦 Thư Viện Python (Venv)</div>
                    <span id="venv-badge" class="badge">Venv Check</span>
                </div>
                <div class="packages-container" id="packages-list">
                    <div style="text-align: center; color: var(--text-muted); padding: 2rem;">Đang quét gói thư viện...</div>
                </div>
            </div>

            <!-- Cột phải: Dọn dẹp dung lượng giải phóng -->
            <div class="card col-4">
                <div class="card-header">
                    <div class="card-title">🧹 Thống Kê Dọn Dẹp</div>
                </div>
                <div class="status-list">
                    <div class="status-item">
                        <div class="item-info">
                            <h4>Môi trường ảo (.venv)</h4>
                            <p>Có thể xóa hoàn toàn</p>
                        </div>
                        <span id="venv-size" style="font-weight:600; color:#fff;">0 MB</span>
                    </div>
                    <div class="status-item">
                        <div class="item-info">
                            <h4>Bộ nhớ cache & tạm</h4>
                            <p>Thư mục tmp/ & cache/</p>
                        </div>
                        <span id="cache-size" style="font-weight:600; color:#fff;">0 MB</span>
                    </div>
                    <div class="status-item">
                        <div class="item-info">
                            <h4>Dữ liệu xuất ra (output/)</h4>
                            <p>Video lồng tiếng mẫu</p>
                        </div>
                        <span id="output-size" style="font-weight:600; color:#fff;">0 MB</span>
                    </div>
                    <div class="status-item" style="border: 1px dashed var(--primary); background: rgba(99, 102, 241, 0.05);">
                        <div class="item-info">
                            <h4 style="color: #a5b4fc;">Dung lượng giải phóng</h4>
                            <p>Tổng dung lượng dọn được</p>
                        </div>
                        <span id="total-savings" style="font-weight:800; color:#818cf8; font-size:1.1rem;">0 MB</span>
                    </div>
                </div>
            </div>

            <!-- Dòng dưới: Tài nguyên model weights không đẩy lên git -->
            <div class="card col-8">
                <div class="card-header">
                    <div class="card-title">🧠 Assets & Model Weights (Không lên Git)</div>
                </div>
                <div style="display:grid; grid-template-columns: 1fr 1fr; gap: 1rem;">
                    <div>
                        <h3 style="font-size: 1rem; margin-bottom: 0.5rem; color:#fff; display:flex; align-items:center; gap: 5px;">
                            🎤 RVC Models (RVC/): <span id="rvc-status-text" class="badge" style="padding: 2px 8px; font-size:10px;">Checking</span>
                        </h3>
                        <ul class="asset-list" id="rvc-list">
                            <li class="asset-item" style="color:var(--text-muted);">Đang tìm kiếm file...</li>
                        </ul>
                    </div>
                    <div>
                        <h3 style="font-size: 1rem; margin-bottom: 0.5rem; color:#fff; display:flex; align-items:center; gap: 5px;">
                            📁 Khác (models/): <span id="models-status-text" class="badge" style="padding: 2px 8px; font-size:10px;">Checking</span>
                        </h3>
                        <ul class="asset-list" id="models-list">
                            <li class="asset-item" style="color:var(--text-muted);">Đang tìm kiếm file...</li>
                        </ul>
                    </div>
                </div>
            </div>

            <!-- Card cấu hình nhanh & đẩy git -->
            <div class="card col-4">
                <div class="card-header">
                    <div class="card-title">💡 Trạng Thái Cấu Hình</div>
                </div>
                <div class="status-list" style="margin-bottom: 1rem;">
                    <div class="status-item">
                        <div class="item-info">
                            <h4>config.json</h4>
                            <p>Cấu hình chạy cục bộ</p>
                        </div>
                        <span id="config-status" class="badge">Checking</span>
                    </div>
                    <div class="status-item">
                        <div class="item-info">
                            <h4>Kokoro Submodule</h4>
                            <p>Kokoro-Vietnamese-main</p>
                        </div>
                        <span id="kokoro-sub-status" class="badge">Checking</span>
                    </div>
                </div>
                <p style="font-size:0.8rem; color:var(--text-muted); line-height: 1.4;">
                    ⚠️ <b>Chú ý:</b> Trước khi xóa thư mục này, hãy chắc chắn bạn đã <b>đẩy toàn bộ mã nguồn lên Git</b>. Các model weights (.pth, .index) đã bị .gitignore chặn, bạn cần backup chúng ra ngoài hoặc tải lại theo link hướng dẫn.
                </p>
            </div>
        </div>

        <div style="display:flex; justify-content:center; gap:1rem; margin-top:2rem;">
            <button class="btn btn-secondary" onclick="runCleanupCmds()" style="padding: 0.8rem 1.5rem; border-radius: 9999px;">
                🧹 Hiện Lệnh Dọn Dẹp Rác
            </button>
            <button class="btn btn-primary" onclick="openRestoreModal()" style="padding: 0.8rem 2rem; border-radius: 9999px; font-weight:700;">
                🚀 Kiểm Tra & Phục Hồi Dự Án
            </button>
        </div>
    </div>

    <!-- Floating Action Button -->
    <div class="floating-action">
        <button class="btn-glow" onclick="openRestoreModal()">
            ⚡ Kiểm Tra Cần Tải
        </button>
    </div>

    <!-- Modal Form Nổi kiểm tra tải về và phục hồi -->
    <div class="modal" id="restore-modal">
        <div class="modal-content">
            <button class="modal-close" onclick="closeRestoreModal()">&times;</button>
            
            <div class="modal-header">
                <h2>📦 Setup & Restore Guide Manager</h2>
                <p>Form kiểm tra các thành phần cần tải về khi cài lại dự án trên máy mới.</p>
            </div>

            <div class="tabs">
                <button class="tab-btn active" onclick="switchTab('tab-download')">🔗 Các Thành Phần Cần Tải</button>
                <button class="tab-btn" onclick="switchTab('tab-commands')">💻 Lệnh Khôi Phục Nhanh</button>
                <button class="tab-btn" onclick="switchTab('tab-config')">⚙️ Tùy Biến Cấu Hình</button>
            </div>

            <!-- Tab 1: Download Checklist -->
            <div class="tab-content active" id="tab-download">
                <div style="margin-bottom: 1.5rem; font-size:0.95rem; line-height: 1.5;">
                    <p>Dưới đây là checklist các tài nguyên nặng và công cụ mà bạn cần tải về (do không đẩy lên Git). Bạn có thể đánh dấu chọn khi đã tải xong.</p>
                </div>
                
                <div class="status-list" style="gap:0.75rem;">
                    <!-- FFmpeg -->
                    <div class="status-item" style="flex-direction: column; align-items: flex-start; gap: 0.5rem;">
                        <div style="display:flex; justify-content:space-between; width:100%; align-items:center;">
                            <h4 style="color:#a5b4fc;">1. Công cụ FFmpeg (Bắt buộc)</h4>
                            <span class="badge badge-success">Free Utility</span>
                        </div>
                        <p style="font-size:0.85rem; color:var(--text-muted);">
                            Dùng để xử lý file video/audio, cắt ghép giọng nói tiếng Việt đè lên video.
                        </p>
                        <div style="display:flex; gap:10px; margin-top:5px;">
                            <a href="https://ffmpeg.org/download.html" target="_blank" class="btn btn-secondary" style="padding: 4px 10px; font-size:0.75rem;">🌐 Trang chủ tải FFmpeg</a>
                            <button class="btn btn-secondary" onclick="copyText('sudo apt install ffmpeg -y')" style="padding: 4px 10px; font-size:0.75rem;">📋 Lệnh Ubuntu</button>
                            <button class="btn btn-secondary" onclick="copyText('brew install ffmpeg')" style="padding: 4px 10px; font-size:0.75rem;">📋 Lệnh macOS</button>
                        </div>
                    </div>

                    <!-- Kokoro weights -->
                    <div class="status-item" style="flex-direction: column; align-items: flex-start; gap: 0.5rem;">
                        <div style="display:flex; justify-content:space-between; width:100%; align-items:center;">
                            <h4 style="color:#a5b4fc;">2. Kokoro Vietnamese Model Weights (TTS)</h4>
                            <span class="badge badge-warning" style="text-transform:none;">Nặng ~ 340 MB</span>
                        </div>
                        <p style="font-size:0.85rem; color:var(--text-muted);">
                            Model sinh giọng đọc tiếng Việt siêu tốc. Sau khi tải về, đặt vào thư mục <code>models/kokoro_vi/</code>.
                        </p>
                        <div style="display:flex; gap:10px; margin-top:5px; flex-wrap: wrap;">
                            <a href="https://github.com/asAlternative/Kokoro-Vietnamese" target="_blank" class="btn btn-secondary" style="padding: 4px 10px; font-size:0.75rem;">🌐 Repo Kokoro-Vietnamese</a>
                            <a href="https://huggingface.co/asAlternative/Kokoro-Vietnamese/resolve/main/vietnamese_g2p.pt" target="_blank" class="btn btn-primary" style="padding: 4px 10px; font-size:0.75rem; background:#10b981;">⬇️ Tải vietnamese_g2p.pt</a>
                            <a href="https://huggingface.co/hexgrad/Kokoro-82M/resolve/main/kokoro-v0_19.pth" target="_blank" class="btn btn-primary" style="padding: 4px 10px; font-size:0.75rem; background:#10b981;">⬇️ Tải kokoro-v0_19.pth</a>
                        </div>
                    </div>

                    <!-- Whisper weights -->
                    <div class="status-item" style="flex-direction: column; align-items: flex-start; gap: 0.5rem;">
                        <div style="display:flex; justify-content:space-between; width:100%; align-items:center;">
                            <h4 style="color:#a5b4fc;">3. Faster-Whisper Models (ASR - Nhận dạng giọng nói)</h4>
                            <span class="badge badge-warning" style="text-transform:none;" id="whisper-size-badge">Nặng ~ 150MB - 1.5GB</span>
                        </div>
                        <p style="font-size:0.85rem; color:var(--text-muted);">
                            Dùng để bóc tách lời thoại tiếng Trung. Mặc định Faster-Whisper sẽ tự tải về cache khi chạy lần đầu, nhưng bạn có thể download thủ công đặt vào <code>models/whisper/</code>.
                        </p>
                        <div style="display:flex; gap:10px; margin-top:5px;">
                            <a href="https://huggingface.co/Systran" target="_blank" class="btn btn-secondary" style="padding: 4px 10px; font-size:0.75rem;">🌐 HuggingFace Systran</a>
                            <select id="whisper-model-select" class="select-input" style="width: auto; padding: 4px 10px; font-size:0.75rem; height:28px;" onchange="updateWhisperBadge()">
                                <option value="small">Model: small (Nhẹ, Khuyên dùng)</option>
                                <option value="medium">Model: medium (Chính xác hơn, Nặng)</option>
                                <option value="large-v3">Model: large-v3 (Chuyên nghiệp, Rất Nặng)</option>
                            </select>
                        </div>
                    </div>

                    <!-- RVC Models -->
                    <div class="status-item" style="flex-direction: column; align-items: flex-start; gap: 0.5rem;">
                        <div style="display:flex; justify-content:space-between; width:100%; align-items:center;">
                            <h4 style="color:#a5b4fc;">4. Các File Mô Hình Giọng RVC (.pth & .index)</h4>
                            <span class="badge badge-danger">⚠️ PHẢI BACKUP RA NGOÀI</span>
                        </div>
                        <p style="font-size:0.85rem; color:var(--text-muted);">
                            Thư mục <code>RVC/</code> chứa các giọng đọc đặc thù của bạn. <b>Chúng không thể tải lại từ internet</b> vì là giọng bạn tự phát triển/lưu trữ. Hãy copy thư mục <code>RVC/</code> và <code>models/rvc/</code> ra USB hoặc Google Drive trước khi dọn máy!
                        </p>
                    </div>
                </div>
            </div>

            <!-- Tab 2: Lệnh khôi phục nhanh -->
            <div class="tab-content" id="tab-commands">
                <p style="font-size:0.9rem; color:var(--text-muted); margin-bottom:1rem;">
                    Sau khi clone dự án từ GitHub về trên máy mới, bạn hãy mở terminal và copy-paste các câu lệnh sau để dựng lại dự án:
                </p>
                
                <h4 style="color:#fff; font-size:0.95rem; margin-top:1rem;">Bước A: Clone dự án & setup submodule</h4>
                <div class="code-block">
                    <button class="btn-copy" onclick="copyText('git clone <YOUR_GITHUB_REPO_URL> trung-viet-videp\ncd trung-viet-videp\ngit submodule update --init --recursive')">Copy</button>
                    git clone &lt;YOUR_GITHUB_REPO_URL&gt; trung-viet-videp<br>
                    cd trung-viet-videp<br>
                    git submodule update --init --recursive
                </div>

                <h4 style="color:#fff; font-size:0.95rem; margin-top:1rem;">Bước B: Thiết lập virtualenv & Cài dependencies</h4>
                <p style="font-size:0.8rem; color:var(--text-muted);">Dùng Makefile đi kèm dự án để setup tự động:</p>
                <div class="code-block">
                    <button class="btn-copy" onclick="copyText('make setup')">Copy</button>
                    make setup
                </div>

                <h4 style="color:#fff; font-size:0.95rem; margin-top:1rem;">Bước C: Clone Kokoro-Vietnamese nếu submodule trống</h4>
                <div class="code-block">
                    <button class="btn-copy" onclick="copyText('git clone https://github.com/asAlternative/Kokoro-Vietnamese Kokoro-Vietnamese-main')">Copy</button>
                    git clone https://github.com/asAlternative/Kokoro-Vietnamese Kokoro-Vietnamese-main
                </div>

                <h4 style="color:#fff; font-size:0.95rem; margin-top:1rem;">Bước D: Chạy thử smoke-test và khởi động UI</h4>
                <div class="code-block">
                    <button class="btn-copy" onclick="copyText('make kokoro-smoke\nmake dev')">Copy</button>
                    # Chạy thử sinh giọng nói tiếng Việt<br>
                    make kokoro-smoke<br>
                    # Khởi động ứng dụng giao diện Desktop<br>
                    make dev
                </div>
            </div>

            <!-- Tab 3: Tùy biến cấu hình máy -->
            <div class="tab-content" id="tab-config">
                <div class="form-group">
                    <label class="form-label">Chọn Thiết Bị Chạy (Hardware Accelerator)</label>
                    <select id="device-select" class="select-input" onchange="generateConfigPreview()">
                        <option value="cpu">Chỉ CPU (Không có card đồ họa Nvidia)</option>
                        <option value="cuda">NVIDIA CUDA GPU (Tốc độ tối đa, khuyên dùng)</option>
                    </select>
                </div>

                <div class="form-group">
                    <label class="form-label">Xem thử file <code>config.json</code> cần khôi phục</label>
                    <div class="code-block" style="margin-top:0;">
                        <button class="btn-copy" onclick="copyConfig()">Copy JSON</button>
                        <pre id="config-preview" style="white-space: pre-wrap; word-break: break-all;"></pre>
                    </div>
                </div>
            </div>

            <div style="display:flex; justify-content:flex-end; gap:0.5rem; margin-top:1.5rem; border-top: 1px solid rgba(255, 255, 255, 0.08); padding-top:1rem;">
                <button class="btn btn-secondary" onclick="closeRestoreModal()">Đóng cửa sổ</button>
                <button class="btn btn-primary" onclick="copyText('git status')">📋 Kiểm tra Git Status</button>
            </div>
        </div>
    </div>

    <!-- Toast notification -->
    <div class="toast" id="toast-notify">Đã sao chép vào bộ nhớ tạm!</div>

    <!-- Modal Dọn Dẹp -->
    <div class="modal" id="cleanup-modal">
        <div class="modal-content" style="max-width:550px;">
            <button class="modal-close" onclick="closeCleanupModal()">&times;</button>
            <div class="modal-header">
                <h2 style="color:var(--danger);">🧹 Lệnh Dọn Dẹp Trước Khi Đẩy Lên Git</h2>
                <p>Chạy các lệnh này ở thư mục dự án để xóa cache tạm, giúp giảm dung lượng cực lớn trước khi nén hoặc đẩy lên GitHub.</p>
            </div>
            <div class="code-block">
                <button class="btn-copy" onclick="copyText('rm -rf .venv tmp/ cache/ output/web/ output/kokoro_worker_smoke.wav\nfind . -type d -name __pycache__ -exec rm -rf {} +')">Copy All</button>
                # Xóa môi trường ảo và thư mục tạm<br>
                rm -rf .venv tmp/ cache/ output/web/<br>
                # Xóa cache pyc của Python<br>
                find . -type d -name "__pycache__" -exec rm -rf {} +
            </div>
            <div style="margin-top:1rem; font-size:0.85rem; color:var(--text-muted); line-height:1.4;">
                ⚠️ <b>Chú ý:</b> Lệnh này sẽ xóa thư mục <code>.venv</code>. Bạn sẽ phải chạy <code>make setup</code> để cài lại các thư viện sau này.
            </div>
            <div style="display:flex; justify-content:flex-end; margin-top:1.5rem;">
                <button class="btn btn-secondary" onclick="closeCleanupModal()">Đóng</button>
            </div>
        </div>
    </div>

    <script>
        // Load data dynamically from python injection
        const data = {{SYSTEM_DATA_PLACEHOLDER}};

        function updateUI() {
            // Python check
            const pyStatus = document.getElementById('py-status');
            pyStatus.innerText = data.python.ok ? 'ĐÃ CÀI (' + data.python.version + ')' : 'CHƯA CÓ';
            pyStatus.className = data.python.ok ? 'badge badge-success' : 'badge badge-danger';

            // Ffmpeg check
            const ffmpegStatus = document.getElementById('ffmpeg-status');
            ffmpegStatus.innerText = data.ffmpeg.ok ? 'ĐÃ CÀI' : 'CHƯA CÓ';
            ffmpegStatus.className = data.ffmpeg.ok ? 'badge badge-success' : 'badge badge-danger';

            // Git check
            const gitStatus = document.getElementById('git-status');
            gitStatus.innerText = data.git.ok ? 'ĐÃ CÀI' : 'CHƯA CÓ';
            gitStatus.className = data.git.ok ? 'badge badge-success' : 'badge badge-danger';

            // Venv status
            const venvBadge = document.getElementById('venv-badge');
            venvBadge.innerText = data.venv.exists ? 'Đã thiết lập' : 'Chưa có';
            venvBadge.className = data.venv.exists ? 'badge badge-success' : 'badge badge-warning';

            // Sizes
            document.getElementById('venv-size').innerText = data.cleanup.venv;
            document.getElementById('cache-size').innerText = data.cleanup.tmp + ' (tmp) / ' + data.cleanup.cache + ' (cache)';
            document.getElementById('output-size').innerText = data.cleanup.output;
            document.getElementById('total-savings').innerText = data.cleanup.total_savings;

            // Config / Submodule status
            const configStatus = document.getElementById('config-status');
            const hasConfig = data.assets.configs.config_json.exists;
            configStatus.innerText = hasConfig ? 'Sẵn sàng' : 'Dùng Example';
            configStatus.className = hasConfig ? 'badge badge-success' : 'badge badge-warning';

            const kokoroSubStatus = document.getElementById('kokoro-sub-status');
            const hasKokoroSub = data.assets.kokoro_submodule.exists;
            kokoroSubStatus.innerText = hasKokoroSub ? 'Đã tải (' + formatBytes(data.assets.kokoro_submodule.size) + ')' : 'Trống';
            kokoroSubStatus.className = hasKokoroSub ? 'badge badge-success' : 'badge badge-danger';

            // Render python packages list
            const pkgContainer = document.getElementById('packages-list');
            pkgContainer.innerHTML = '';
            if (data.packages.length === 0) {
                pkgContainer.innerHTML = '<div style="text-align:center;color:var(--text-muted);padding:2rem;">Không tìm thấy file requirements-kokoro.txt</div>';
            } else {
                data.packages.forEach(pkg => {
                    const row = document.createElement('div');
                    row.className = 'package-row';
                    
                    const nameSpan = document.createElement('span');
                    nameSpan.className = 'package-name';
                    nameSpan.innerText = pkg.display;
                    
                    const badge = document.createElement('span');
                    badge.className = pkg.ok ? 'badge badge-success' : 'badge badge-danger';
                    badge.style.fontSize = '9px';
                    badge.style.padding = '2px 6px';
                    badge.innerText = pkg.ok ? 'OK ' + (pkg.version ? pkg.version : '') : 'Thiếu';
                    
                    row.appendChild(nameSpan);
                    row.appendChild(badge);
                    pkgContainer.appendChild(row);
                });
            }

            // Render RVC assets
            const rvcList = document.getElementById('rvc-list');
            const rvcStatusText = document.getElementById('rvc-status-text');
            rvcList.innerHTML = '';
            if (data.assets.rvc_assets.files.length === 0) {
                rvcList.innerHTML = '<li class="asset-item" style="color:var(--warning); justify-content:center;">⚠️ Trống! Không thấy mô hình giọng nói nào</li>';
                rvcStatusText.innerText = 'Trống';
                rvcStatusText.className = 'badge badge-warning';
            } else {
                data.assets.rvc_assets.files.forEach(file => {
                    const li = document.createElement('li');
                    li.className = 'asset-item';
                    li.innerHTML = `<span class="asset-name">🎙️ ${file.name}</span><span class="asset-meta">${file.formatted_size} (${file.type})</span>`;
                    rvcList.appendChild(li);
                });
                rvcStatusText.innerText = data.assets.rvc_assets.files.length + ' files';
                rvcStatusText.className = 'badge badge-success';
            }

            // Render models directory assets
            const modelsList = document.getElementById('models-list');
            const modelsStatusText = document.getElementById('models-status-text');
            modelsList.innerHTML = '';
            const otherModels = data.assets.models_assets.files;
            if (otherModels.length === 0) {
                modelsList.innerHTML = '<li class="asset-item" style="color:var(--text-muted); justify-content:center;">Thư mục models/ đang trống</li>';
                modelsStatusText.innerText = 'Trống';
                modelsStatusText.className = 'badge badge-warning';
            } else {
                otherModels.forEach(file => {
                    const li = document.createElement('li');
                    li.className = 'asset-item';
                    li.innerHTML = `<span class="asset-name">📄 ${file.rel_path}</span><span class="asset-meta">${file.formatted_size}</span>`;
                    modelsList.appendChild(li);
                });
                modelsStatusText.innerText = otherModels.length + ' files';
                modelsStatusText.className = 'badge badge-success';
            }
        }

        function formatBytes(bytes) {
            if (bytes === 0) return '0 B';
            const k = 1024;
            const sizes = ['B', 'KB', 'MB', 'GB'];
            const i = Math.floor(Math.log(bytes) / Math.log(k));
            return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
        }

        // Modal triggers
        function openRestoreModal() {
            document.getElementById('restore-modal').classList.add('active');
            generateConfigPreview();
        }

        function closeRestoreModal() {
            document.getElementById('restore-modal').classList.remove('active');
        }

        function openCleanupModal() {
            document.getElementById('cleanup-modal').classList.add('active');
        }

        function closeCleanupModal() {
            document.getElementById('cleanup-modal').classList.remove('active');
        }

        function runCleanupCmds() {
            openCleanupModal();
        }

        // Tab switcher
        function switchTab(tabId) {
            const tabs = document.querySelectorAll('.tab-content');
            tabs.forEach(tab => tab.classList.remove('active'));
            
            const tabBtns = document.querySelectorAll('.tab-btn');
            tabBtns.forEach(btn => btn.classList.remove('active'));
            
            document.getElementById(tabId).classList.add('active');
            event.target.classList.add('active');
        }

        // Copy actions
        function copyText(text) {
            navigator.clipboard.writeText(text).then(() => {
                showToast("Đã sao chép vào bộ nhớ tạm!");
            });
        }

        function showToast(message) {
            const toast = document.getElementById('toast-notify');
            toast.innerText = message;
            toast.classList.add('show');
            setTimeout(() => {
                toast.classList.remove('show');
            }, 2000);
        }

        // Config generation preview
        function generateConfigPreview() {
            const device = document.getElementById('device-select').value;
            const rvcDevice = device === 'cuda' ? 'cuda:0' : 'cpu';
            const asrCompute = device === 'cuda' ? 'float16' : 'int8';
            
            const config = {
                "default_whisper_model": "small",
                "default_device": device,
                "rvc": {
                    "device": rvcDevice,
                    "command_template": "PYTHONPATH=backend/src .venv/bin/python tools/rvc_webui_infer.py --device {device} --model {model} --index {index} --input {input} --output {output}"
                },
                "asr": {
                    "device": device,
                    "compute_type": asrCompute
                },
                "tts": {
                    "default_voice": "diem_trinh",
                    "device": device
                }
            };
            
            document.getElementById('config-preview').innerText = JSON.stringify(config, null, 4);
        }

        function copyConfig() {
            const pre = document.getElementById('config-preview');
            copyText(pre.innerText);
        }

        function updateWhisperBadge() {
            const model = document.getElementById('whisper-model-select').value;
            const badge = document.getElementById('whisper-size-badge');
            if (model === 'small') {
                badge.innerText = 'Nặng ~ 460 MB';
            } else if (model === 'medium') {
                badge.innerText = 'Nặng ~ 1.5 GB';
            } else if (model === 'large-v3') {
                badge.innerText = 'Nặng ~ 3.0 GB';
            }
        }

        // Initialize UI
        window.onload = function() {
            updateUI();
            updateWhisperBadge();
        }
    </script>
</body>
</html>
"""

    report_path = PROJECT_ROOT / "check_env_report.html"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html_template.replace("{{SYSTEM_DATA_PLACEHOLDER}}", json.dumps(system_data)))
        
    print(f"🎉 Đã tạo báo cáo kiểm tra môi trường tại: {report_path}")
    print("🌐 Đang tự động mở báo cáo trên trình duyệt...")
    webbrowser.open(f"file://{report_path.resolve()}")
    print("====================================================")
    print("Hãy xem kỹ danh sách tài nguyên cần sao lưu (RVC models, configs) trước khi xóa dự án nhé!")
    print("====================================================")

if __name__ == "__main__":
    main()
