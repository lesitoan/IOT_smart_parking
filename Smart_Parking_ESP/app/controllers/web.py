from flask import Blueprint, Response, jsonify, render_template

web_bp = Blueprint('web', __name__)

@web_bp.route('/')
def index():
    return render_template('index.html')


@web_bp.route('/camera/detect-stream')
def detect_stream():
    from app.services.license_stream import generate_license_frames

    return Response(
        generate_license_frames(),
        mimetype='multipart/x-mixed-replace; boundary=frame'
    )


@web_bp.route('/camera/debug')
def camera_debug():
    from app.services.license_stream import get_camera_debug_info

    return jsonify(get_camera_debug_info())
