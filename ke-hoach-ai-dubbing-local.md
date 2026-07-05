# Ke Hoach Du An AI Dubbing Local

> Tai lieu nay tom tat toan bo yeu cau va huong giai quyet da chot trong buoi trao doi. Muc tieu la dung lam brief/technical plan truoc khi chuyen sang du an rieng de trien khai.

## 1. Muc Tieu

Xay dung ung dung desktop giup bien video tieng Trung thanh video tieng Viet long tieng bang AI, co kha nang canh thoi gian loi thoai theo video goc va tao cam giac giong doc dia phuong/ke chuyen tuong tu dang video mau khach gui.

Video mau khach gui:

- `https://youtu.be/3Cvp6NsJdok?si=utC4wP3mVkSBibXd`

Yeu cau chinh cua khach:

- Dau vao la video tieng Trung.
- Dau ra la video co audio tieng Viet.
- Ban dich tieng Viet can tu nhien, phu hop cach noi dia phuong neu co the.
- Giong doc tieng Viet can co cam giac "co hon", khong bi doc may moc.
- Am thanh tieng Viet can khop tuong doi voi thoi luong cau/canh trong video goc.
- Audio goc tieng Trung can duoc mute hoac giam am luong khi ghep audio tieng Viet.

## 2. Dau Vao

Ung dung can ho tro cac input sau:

- File video goc: `mp4`, `mkv`, `mov` hoac dinh dang ma FFmpeg doc duoc.
- Tuy chon ngon ngu nguon: mac dinh la Chinese.
- Tuy chon ngon ngu dich: mac dinh la Vietnamese.
- Tuy chon model Whisper: `small`, `medium`, hoac model khac tuy cau hinh.
- Tuy chon giong RVC:
  - Giong mien Nam ke chuyen.
  - Giong lao gia.
  - Giong dai hiep.
  - Cac voice model khac co the them sau.
- Tuy chon xu ly audio goc:
  - Mute hoan toan audio goc.
  - Giam am luong audio goc de giu nhac nen/SFX neu can.
- Tuy chon OCR phu de:
  - Bat OCR neu video co subtitle hard-sub tren man hinh.
  - Tat OCR neu chi can boc loi thoai tu audio.

## 3. Dau Ra

Dau ra mong muon:

- Mot file video final, vi du: `output/final_dubbed_vi.mp4`.
- Video giu nguyen hinh anh goc.
- Audio tieng Trung goc bi mute hoac giam volume.
- Audio tieng Viet duoc ghep vao theo timeline.
- Cac file trung gian duoc cache de debug va tiep tuc neu co loi.

Cac file trung gian nen sinh ra:

```text
cache/<job_id>/
  source_audio.wav
  segments_asr.json
  segments_ocr.json
  segments_merged.json
  translated_vi.json
  tts/
    0001.wav
    0002.wav
  rvc/
    0001.wav
    0002.wav
  aligned/
    0001.wav
    0002.wav
  final_audio_vi.wav
```

## 4. Huong San Pham Da Chot

Ung dung cuoi nen la desktop app chay local.

Co hai lua chon GUI:

### Lua Chon 1: Python GUI

Cong nghe co the dung:

- PySide6/PyQt6 neu can GUI dep va on dinh.
- CustomTkinter neu can lam nhanh MVP.
- PyInstaller hoac Nuitka de build `.exe`.

Uu diem:

- Lam nhanh.
- It tang ky thuat.
- De debug pipeline Python.

Nhuoc diem:

- UI kho dat cam giac san pham chuyen nghiep nhu Tauri.

### Lua Chon 2: Tauri v2 + Python Worker

Huong khuyen nghi neu muon app nhin nhu san pham:

```text
Tauri v2 UI
  -> goi Python worker.exe
      -> xu ly AI/audio/video local
```

Uu diem:

- UI dep, nhe, hien dai.
- De lam progress bar, queue job, chon voice, man hinh cau hinh.
- Phu hop khi giao cho khach su dung.

Nhuoc diem:

- Build phuc tap hon.
- Can quan ly them Rust/Node/Tauri.
- Python AI van phai dong goi thanh worker rieng.

## 5. Cau Truc Dong Goi Khuyen Nghi

Khong nen co gang dong goi thanh mot file `.exe` duy nhat vi local TTS + Whisper + RVC + FFmpeg se nang va de loi path/model/CUDA.

Nen dong goi dang portable folder:

```text
AI-Dubbing-App/
  App.exe
  backend/
    worker.exe
  bin/
    ffmpeg.exe
    ffprobe.exe
  models/
    kokoro_vi/
    whisper/
    rvc/
  cache/
  output/
  config.json
```

Voi cach nay, nguoi dung chi can bam `App.exe`, con model va tool nam ben trong thu muc app.

## 6. Cong Nghe Se Su Dung

### 6.1 FFmpeg / ffmpeg-python

Vai tro:

- Tach audio tu video goc.
- Chuyen format audio ve WAV de xu ly.
- Mute hoac giam volume audio goc.
- Ghe audio tieng Viet vao video.
- Render video final.

Thu vien/cong cu:

- `ffmpeg`
- `ffprobe`
- `ffmpeg-python` hoac goi subprocess truc tiep.

Khuyen nghi:

- Dong goi `ffmpeg.exe` va `ffprobe.exe` trong thu muc `bin/`.
- Backend khong nen yeu cau nguoi dung cai FFmpeg rieng.

### 6.2 faster-whisper

Vai tro:

- Boc loi thoai tieng Trung tu audio goc.
- Tao segment co timestamp:
  - `start`
  - `end`
  - `text`

Dau ra mong muon:

```json
[
  {
    "id": 1,
    "start": 0.52,
    "end": 3.84,
    "source_text": "..."
  }
]
```

Ghi chu:

- Model `small` nhe hon, nhanh hon.
- Model `medium` co the chinh xac hon voi tieng Trung nhung nang hon.
- Nen cho cau hinh model tuy may nguoi dung.

### 6.3 OCR Phu De

Vai tro:

- Quet subtitle hard-sub tren video neu co.
- Dung de doi chieu voi ASR khi audio kho nghe hoac nhieu tap am.

Huong xu ly:

- Cat frame theo khoang thoi gian.
- OCR vung co subtitle.
- Gop text OCR voi segment ASR neu timestamp gan nhau.

Ghi chu:

- OCR la tuy chon, khong nen bat buoc o MVP neu chua can.
- Can co cau hinh vung subtitle de tranh OCR nham text khac tren man hinh.

### 6.4 Dich Chinese -> Vietnamese

Cong nghe du kien:

- `deep-translator` goi Google Translate khong chinh thuc.
- DeepL API neu co phuong an mien phi/phu hop.
- Google Cloud Translation API neu can on dinh hon.

Chot tam thoi:

- MVP co the dung `deep-translator`.
- Ban giao khach nen can nhac API on dinh hon neu so luong video nhieu.

Van de can xu ly:

- Cau dich tieng Viet co the dai hon cau goc.
- Can tach/gop cau hop ly de khop timing.
- Can lam sach text, bo ky tu thua, chuan hoa dau cau.
- Can giu ngu nghia tu nhien, khong dich qua sat neu van phong video can dia phuong/ke chuyen.

### 6.5 TTS Local: Kokoro-Vietnamese

Yeu cau da chot:

- TTS phai chay local.
- Khong dung TTS cloud/API cho phan doc tieng Viet.

Lua chon chot:

- Dung Kokoro-Vietnamese lam TTS local.

Ly do:

- Kokoro goc la model nho khoang 82M parameters.
- Nhe hon va hop dong goi desktop hon so voi cac TTS local lon.
- Co cac fork/model Vietnamese nhu Kokoro-Vietnamese.
- Phu hop lam "giong nen" de dua qua RVC.

Vai tro trong pipeline:

```text
Vietnamese text -> Kokoro-Vietnamese local -> Vietnamese speech audio
```

Ghi chu quan trong:

- Kokoro-Vietnamese chua chac du "giong dia phuong/co hon" theo yeu cau cuoi.
- Kokoro nen duoc xem la lop doc tieng Viet ro va tuong doi tu nhien.
- RVC se dam nhan phan timbre, mau giong, dia phuong, lao gia, dai hiep.

Can test ky:

- Dau hoi, nga, nang.
- Cau dai.
- Ten rieng Trung Quoc sau khi dich.
- Toc do sinh audio tren CPU.
- Chat luong audio sau khi dua qua RVC.

### 6.6 RVC Local

Vai tro:

- Chuyen doi timbre/mau giong cua audio Kokoro.
- Tao cam giac giong dia phuong hoac style theo khach:
  - Mien Nam ke chuyen.
  - Lao gia.
  - Dai hiep.
  - Giong khac.

Pipeline:

```text
Kokoro audio -> RVC local -> audio co mau giong mong muon
```

Model RVC can dong goi:

```text
models/rvc/
  mien_nam_ke_chuyen.pth
  mien_nam_ke_chuyen.index
  lao_gia.pth
  lao_gia.index
  dai_hiep.pth
  dai_hiep.index
```

Van de can giai quyet:

- RVC co the nang vi phu thuoc PyTorch/CUDA.
- Chay CPU co the cham.
- Can test may khach co GPU hay khong.
- Can tranh lam mat do ro cua dau tieng Viet sau voice conversion.

### 6.7 pydub / librosa

Vai tro:

- Xu ly audio segment.
- Cat, noi, chen silence.
- Time-stretch de khop timestamp goc.
- Chuan hoa sample rate, volume, format.

Cong thuc timing co ban:

```text
target_duration = segment.end - segment.start
tts_duration = duration(audio_tts_vi)
speed_ratio = tts_duration / target_duration
```

Neu audio tieng Viet dai hon target:

```text
speed_ratio > 1.0 -> can speed up audio
```

Neu audio tieng Viet ngan hon target:

```text
speed_ratio < 1.0 -> co the chen silence hoac stretch nhe
```

Can dat nguong an toan:

- Khong nen speed up qua manh vi se bi gia.
- Goi y nguong:
  - `0.85x` den `1.20x`: xu ly binh thuong.
  - `1.20x` den `1.35x`: chap nhan neu can.
  - Tren `1.35x`: can rut gon ban dich hoac chia lai segment.

## 7. Pipeline Tong The

```text
1. Nguoi dung import video
2. FFmpeg tach audio goc thanh WAV
3. faster-whisper boc loi thoai tieng Trung va timestamp
4. OCR phu de neu nguoi dung bat tuy chon nay
5. Gop/doi chieu ASR + OCR thanh segment sach
6. Dich tung segment Chinese -> Vietnamese
7. Chuan hoa text tieng Viet truoc TTS
8. Kokoro-Vietnamese tao audio tieng Viet local
9. RVC doi mau giong theo voice da chon
10. Do duration audio va timestamp goc
11. Time-stretch/speed-up/chen silence de khop thoi gian
12. Ghep cac segment vao mot timeline audio tieng Viet
13. FFmpeg mute/giam audio goc
14. FFmpeg render video final voi audio tieng Viet
15. Luu output va log xu ly
```

## 8. Logic Khop Tieng Va Tranh De Cau

Van de lon nhat:

- Cau tieng Viet thuong dai hon cau Trung.
- Neu doc theo toc do binh thuong, audio tieng Viet co the tran sang cau tiep theo.
- Neu speed up qua manh, giong nghe vo hon va gia.

Huong giai quyet:

### 8.1 Tinh duration cho tung segment

Moi segment can co:

```json
{
  "id": 1,
  "start": 10.0,
  "end": 13.2,
  "target_duration": 3.2,
  "source_text": "...",
  "translated_text": "...",
  "tts_duration": 4.1,
  "speed_ratio": 1.28
}
```

### 8.2 Xu ly theo nguong

```text
Neu speed_ratio <= 1.20:
  speed up nhe, chap nhan.

Neu 1.20 < speed_ratio <= 1.35:
  speed up nhung can danh dau warning.

Neu speed_ratio > 1.35:
  thu rut gon cau dich hoac chia/gop lai segment.
```

### 8.3 Khong de audio de len cau sau

Khi render timeline:

- Moi segment chi duoc nam trong khoang `start` -> `end` neu co the.
- Neu van tran, can uu tien:
  - Rut gon ban dich.
  - Tang toc trong nguong cho phep.
  - Giam silence giua cau.
  - Cuoi cung moi cho tran nhe neu video goc cung co overlap.

## 9. GUI Can Co

Man hinh toi thieu:

- Nut chon video input.
- Dropdown chon Whisper model.
- Dropdown chon voice RVC.
- Toggle OCR phu de.
- Toggle mute/giam audio goc.
- O chon output folder.
- Nut Start.
- Progress bar.
- Khu vuc log tien trinh.
- Nut mo folder output sau khi xong.

Trang thai job:

```text
Idle
Extracting audio
Transcribing
OCR scanning
Translating
Generating TTS
Converting voice
Aligning audio
Rendering video
Completed
Failed
```

## 10. Van De Can Giai Quyet

### 10.1 Chat luong dich

- Dich may co the dung nghia nhung khong tu nhien.
- Van phong dia phuong/ke chuyen can co buoc rewrite/rut gon cau.
- Neu lam ban cao cap, nen them buoc "Vietnamese rewrite" bang LLM local/API tuy yeu cau.

### 10.2 Khop timing

- Day la phan kho nhat cua san pham.
- Can xu ly cau dai, cau ngan, silence, overlap.
- Can co cache va log tung segment de sua loi.

### 10.3 Chat luong Kokoro-Vietnamese

- Can test thuc te voi video mau.
- Can nghe cac cau dai va cau co dau kho.
- Can xac dinh voice Kokoro nao lam nen tot nhat truoc khi dua qua RVC.

### 10.4 Chat luong RVC

- RVC co the lam giong hay hon nhung cung co the lam mat phat am ro.
- Can test tung model RVC voi audio Kokoro.
- Can chon pitch/formant hop ly neu giong nam/nu khac nhau.

### 10.5 Hieu nang local

- Whisper + Kokoro + RVC deu ton tai nguyen.
- Can co cau hinh CPU/GPU.
- Can benchmark:
  - Video 1 phut.
  - Video 5 phut.
  - Video 10 phut.

### 10.6 Dong goi app

- Khong nen ep thanh single-file exe.
- Nen dong goi portable folder.
- Can dam bao duong dan model/ffmpeg hoat dong sau khi build.
- Can test tren may sach chua cai Python.

### 10.7 Ban quyen va API

- Neu dung model/voice RVC, can dam bao co quyen su dung cho job khach.
- Neu dung Google Translate/DeepL, can ro cach dung API va chi phi.
- Neu ban app cho nguoi khac, khong nen hardcode API key trong client.

## 11. Chot Kien Truc De Trien Khai

Kien truc khuyen nghi:

```text
Tauri v2 Desktop UI
  -> Python worker.exe
      -> FFmpeg
      -> faster-whisper
      -> optional OCR
      -> translator
      -> Kokoro-Vietnamese local TTS
      -> RVC local
      -> pydub/librosa alignment
      -> FFmpeg render final
```

Neu can MVP nhanh:

```text
Python GUI
  -> cung pipeline Python
```

Quyet dinh da chot:

- TTS phai local.
- Kokoro-Vietnamese la ung vien TTS local chinh vi nhe hon.
- RVC van can de tao mau giong dia phuong/style.
- Khong dong goi tat ca thanh mot file exe duy nhat.
- Dong goi portable folder la thuc te nhat.
- Tauri v2 + Python worker la huong san pham dep hon.
- Python GUI la huong ra demo nhanh hon.

## 12. Checklist Trien Khai MVP

- [ ] Tao project moi, khong lam truc tiep trong project hien tai.
- [ ] Viet CLI Python worker nhan input video va output path.
- [ ] Dong goi FFmpeg/FFprobe trong `bin/`.
- [ ] Lam buoc extract audio.
- [ ] Lam ASR bang faster-whisper.
- [ ] Luu `segments_asr.json`.
- [ ] Lam dich Chinese -> Vietnamese.
- [ ] Luu `translated_vi.json`.
- [ ] Tich hop Kokoro-Vietnamese local.
- [ ] Sinh TTS audio tung segment.
- [ ] Tich hop RVC local.
- [ ] Chuyen voice tung segment.
- [ ] Viet logic canh duration/time-stretch.
- [ ] Tao `final_audio_vi.wav`.
- [ ] Render video final bang FFmpeg.
- [ ] Lam GUI don gian de chon video va bam Start.
- [ ] Hien progress/log.
- [ ] Test voi video mau cua khach.
- [ ] Benchmark thoi gian xu ly va chat luong tren may local.

## 13. Cac Cau Hoi Can Xac Nhan Voi Khach

- Khach muon giong mien nao: mien Nam, mien Bac, mien Trung, hay style ke chuyen cu the?
- Khach co chap nhan audio goc bi mute hoan toan khong, hay muon giu nhac nen/SFX?
- Video dau vao trung binh dai bao nhieu phut?
- Can xu ly batch nhieu video hay tung video mot?
- Khach uu tien toc do hay chat luong?
- Co can subtitle tieng Viet hien tren video khong, hay chi long tieng?
- Co can giu lai tieng Trung nho o nen khong?
- Output can dung format nao: `mp4 h264/aac` hay format khac?

## 14. Dinh Nghia Thanh Cong

MVP duoc xem la thanh cong neu:

- Import duoc video tieng Trung.
- Boc duoc loi thoai va timestamp bang faster-whisper.
- Dich duoc sang tieng Viet.
- Sinh duoc audio tieng Viet local bang Kokoro-Vietnamese.
- Doi duoc mau giong bang RVC local.
- Ghep audio tieng Viet vao video final.
- Audio tieng Viet khong de cau nghiem trong.
- File output mo duoc binh thuong tren trinh phat video pho bien.
- App chay duoc tren may khong cai san Python.

## 15. Ket Luan

Du an nen duoc trien khai theo huong AI dubbing local co cache tung buoc. Phan TTS da chot la local, nen Kokoro-Vietnamese la lua chon thuc dung vi nhe va de dong goi hon. RVC giu vai tro tao mau giong dia phuong/style, con Kokoro tao audio tieng Viet nen. Diem kho nhat khong phai chi la ASR hay TTS, ma la timing alignment: lam sao de cau tieng Viet khop voi timestamp goc ma van nghe tu nhien.

Huong san pham nen la Tauri v2 + Python worker neu can giao dien chuyen nghiep. Neu can ra demo nhanh, co the bat dau bang Python GUI roi tach sang Tauri sau.
