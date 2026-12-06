// ESP32 + servo tong sampah.
// Perintah lewat Serial (115200):
//   O  -> buka, menutup otomatis setelah LAMA_BUKA (dipakai program Python)
//   1  -> buka, tetap terbuka (manual)
//   0  -> tutup sekarang (manual)
// Wiring: sinyal servo -> GPIO 18, VCC servo -> 5V/VIN, GND -> GND.
// Library: ESP32Servo (Arduino IDE > Library Manager).
#include <ESP32Servo.h>

const unsigned long LAMA_BUKA = 3500;  // milidetik, untuk perintah O (dashboard juga mengirim 0 pada detik yang sama)

// Sesuaikan dengan cara servo terpasang. Kalau terbalik, tukar dua angka ini.
const int SUDUT_BUKA = 0;    // di alat ini sudut 0 membuka tutup
const int SUDUT_TUTUP = 90;  // di alat ini sudut 90 menutup tutup

Servo tutup;
bool otomatis = false;  // true = sedang menunggu menutup otomatis
unsigned long waktuBuka = 0;

void buka() {
  tutup.write(SUDUT_BUKA);
  Serial.println("TERBUKA");
}

void tutupKan() {
  tutup.write(SUDUT_TUTUP);
  Serial.println("TERTUTUP");
}

void setup() {
  Serial.begin(115200);
  tutup.attach(18);
  tutupKan();
  Serial.println("Siap. O = buka lalu tutup otomatis, 1 = buka, 0 = tutup.");
}

void loop() {
  if (Serial.available()) {
    char c = Serial.read();
    if (c == 'O' || c == 'o') {
      if (!otomatis) {
        buka();
        otomatis = true;
        waktuBuka = millis();
      } else {
        Serial.println("O diabaikan, tutup masih terbuka");
      }
    } else if (c == '1') {
      otomatis = false;
      buka();
    } else if (c == '0') {
      otomatis = false;
      tutupKan();
    }
  }
  if (otomatis && millis() - waktuBuka > LAMA_BUKA) {
    otomatis = false;
    tutupKan();
  }
}
