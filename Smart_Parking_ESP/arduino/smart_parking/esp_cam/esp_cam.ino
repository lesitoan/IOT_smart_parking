#include "esp_camera.h"
#include <WiFi.h>
#include <WebServer.h>

// ===== CẤU HÌNH WIFI =====
const char* ssid = "Kim Ngan";
const char* password = "12341234";

WebServer server(80);

// ===== ĐỊNH NGHĨA PIN AI-THINKER =====
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

// ===== HÀM XỬ LÝ STREAM =====
void handle_stream() {
  WiFiClient client = server.client();
  String response = "HTTP/1.1 200 OK\r\n";
  response += "Content-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n";
  server.sendContent(response);

  while (client.connected()) {
    camera_fb_t * fb = esp_camera_fb_get();
    if (!fb) break;

    server.sendContent("--frame\r\n");
    server.sendContent("Content-Type: image/jpeg\r\n\r\n");
    client.write(fb->buf, fb->len);
    server.sendContent("\r\n");

    esp_camera_fb_return(fb);
    delay(90);
    yield();
  }
}

void setup() {
  Serial.begin(115200);

  // ===== CẤU HÌNH CAMERA =====
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.grab_mode = CAMERA_GRAB_LATEST;

  // Kiểm tra PSRAM để tối ưu độ mượt khi stream
  if (psramFound()) {
    config.frame_size = FRAMESIZE_QVGA;
    config.jpeg_quality = 14;
    config.fb_count = 2;
  } else {
    config.frame_size = FRAMESIZE_QQVGA;
    config.jpeg_quality = 16;
    config.fb_count = 1;
  }

  // Khởi tạo Camera
  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed with error 0x%x", err);
    return;
  }

  // ===== TỐI ƯU HÌNH ẢNH (SỬA NGƯỢC & LÀM NÉT) =====
  sensor_t * s = esp_camera_sensor_get();
  
  // 1. Chỉnh ngược ảnh (Thử thay đổi 0/1 cho đến khi đúng ý bạn)
  s->set_vflip(s, 1);      // 1 là lật dọc, 0 là bình thường
  s->set_hmirror(s, 0);    // 1 là lật ngang (gương), 0 là bình thường

  // 2. Chỉnh độ nét và chất lượng hiển thị
  s->set_brightness(s, 1);  // Tăng độ sáng nhẹ (-2 đến 2)
  s->set_contrast(s, 1);    // Tăng độ tương phản giúp ảnh sắc cạnh hơn
  s->set_saturation(s, 0);  // Độ bão hòa màu
  s->set_sharpness(s, 2);   // 🔥 TĂNG ĐỘ SẮC NÉT (Mức cao nhất là 2)
  s->set_gain_ctrl(s, 1);   // Tự động tăng độ sáng khi thiếu sáng
  s->set_whitebal(s, 1);    // Tự động cân bằng trắng

  // ===== KẾT NỐI WIFI =====
  WiFi.begin(ssid, password);
  WiFi.setSleep(false); // Quan trọng: Tắt sleep để stream không giật

  Serial.print("Connecting WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println("\nWiFi connected!");
  Serial.print("Stream: http://");
  Serial.println(WiFi.localIP());

  server.on("/", HTTP_GET, handle_stream);
  server.begin();
}

void loop() {
  server.handleClient();
}
