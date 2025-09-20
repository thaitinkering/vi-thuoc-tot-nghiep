PORT = 1024
CAM_SRC = f"rtsp://127.0.0.1:{PORT}/h264.sdp"   # đổi “h264.sdp” nếu app RTSP không dùng .sdp
MODEL  = r"C:\Users\thain\Documents\vi_thuoc_tot_nghiep\model\best.pt"  # tên thật
IMGsz, CONF, IOU = 640, 0.5, 0.5
SCALE_PREVIEW = 0.5
SAVE_NG_IMAGE = True
SAVE_DIR_NG = r"C:\Users\thain\Documents\vi_thuoc_tot_nghiep\runs\images_ng"
NG_CLASSES = {"nut-thuoc","vo-thuoc","mat-thuoc"}

# PLC: để None nếu chưa cắm
COM_PORT, BAUD, PARITY = None, 9600, "N"

# ADB
ADB_PATH = r"C:\Users\thain\Documents\vi_thuoc_tot_nghiep\platform-tools-latest-windows\platform-tools\adb.exe"
USE_ADB_FORWARD = True

# FFmpeg options để giảm chờ
OPENCV_FFMPEG_CAPTURE_OPTIONS = (
    "rtsp_transport;tcp|stimeout;2000000|max_delay;300000|buffer_size;102400"
)
