# Đóng gói bộ cài Windows

Đường phát hành thử nghiệm là một file `TrungVietViDep-Setup.exe` unsigned, cài
theo user vào `%LOCALAPPDATA%\TrungVietViDep`. Bộ cài không yêu cầu Admin và
không tạo shortcut.

## Thành phần

- `packaging/windows/Launcher.cs`: launcher không hiện cửa sổ console.
- `packaging/windows/install-runtime.ps1`: cài Python, dependency và FFmpeg.
- `packaging/windows/self_check.py`: kiểm tra runtime sau cài đặt.
- `packaging/windows/installer.iss`: cấu hình Inno Setup.
- `packaging/windows/build.ps1`: build launcher và Setup.exe trên Windows.
- `.github/workflows/build-windows-installer.yml`: Windows CI chính thức.

Runtime dùng Python 3.11 do `uv` quản lý riêng trong thư mục cài. PyTorch CUDA
được cài để cùng một bản hỗ trợ cả CPU và NVIDIA GPU; chế độ được chọn trong Qt.

## Asset bundle riêng

Các thư mục/model sau đang bị loại khỏi git và bắt buộc phải có khi build:

```text
Kokoro-Vietnamese-main/
tools/Retrieval-based-Voice-Conversion-WebUI/
RVC/v1.pth
RVC/v1.index
RVC/v2.pth
RVC/v2.index
```

Khi build CI, nén đúng cấu trúc trên thành ZIP, tải lên nơi HTTPS riêng và đặt
repository secret `WINDOWS_ASSET_BUNDLE_URL` bằng URL tải trực tiếp. Không đặt
API key, token hoặc credential bên trong ZIP hay installer.

## Build trên máy Windows

Yêu cầu:

- Windows 10/11 x64
- Python 3.11 trên PATH (chỉ dùng cho validator)
- Inno Setup 6
- Asset bundle đã giải nén vào repository

Chạy:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\packaging\windows\build.ps1
```

Kết quả:

```text
dist/windows/TrungVietViDep-Setup.exe
dist/windows/TrungVietViDep-Setup.exe.sha256
```

Chỉ kiểm tra source, không build native:

```powershell
.\packaging\windows\build.ps1 -SourceOnly
```

## Build bằng GitHub Actions

1. Cấu hình secret `WINDOWS_ASSET_BUNDLE_URL`.
2. Mở Actions > **Build Windows installer** > **Run workflow**.
3. Bật `full_smoke` khi muốn CI cài toàn bộ dependency, chạy self-check và gỡ cài đặt.
4. Tải artifact `TrungVietViDep-Windows-Installer`.

Workflow dùng runner Windows thật để compile C# launcher và Inno Setup. Linux
chỉ kiểm tra source; không được coi một file chưa qua Windows workflow là bản giao khách.

## Kiểm thử trên Windows sạch

Nên dùng Windows Sandbox hoặc máy ảo:

1. So SHA-256 của Setup.exe với file `.sha256`.
2. Mở installer; với bản unsigned chọn SmartScreen **More info > Run anyway**.
3. Xác nhận không yêu cầu Admin và không tạo Desktop/Start Menu shortcut.
4. Chờ provisioning hoàn tất; kiểm tra `%LOCALAPPDATA%\TrungVietViDep\logs\setup.log`.
5. Mở `TrungVietViDep.exe`.
6. Test CPU với video ngắn.
7. Trên máy NVIDIA, test GPU và xác nhận `torch.cuda.is_available()` là `true`.
8. Test đường dẫn video có dấu tiếng Việt và khoảng trắng.
9. Test luồng Phân tích > sửa timeline > Render.
10. Gỡ trong Settings > Apps; kiểm tra câu hỏi giữ/xóa thư mục output.

## Hành vi tải lần đầu

Setup tải Python, CUDA PyTorch, dependency và FFmpeg qua Internet. Quá trình có
thể tốn vài GB và kéo dài tùy mạng. Whisper và Kokoro có thể tải model từ
Hugging Face trong lần sử dụng đầu tiên. Log lỗi:

```text
%LOCALAPPDATA%\TrungVietViDep\logs\setup.log
%LOCALAPPDATA%\TrungVietViDep\logs\launcher.log
```

Không có code signing trong bản thử nghiệm nên cảnh báo SmartScreen là dự kiến.
