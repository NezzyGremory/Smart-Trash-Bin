// ESP32 + servo tong sampah.
// Perintah lewat Serial (115200):
//   O  -> buka, menutup otomatis setelah LAMA_BUKA (dipakai program Python)
//   1  -> buka, tetap terbuka (manual)
//   0  -> tutup sekarang (manual)
// Wiring: sinyal servo -> GPIO 18, VCC servo -> 5V/VIN, GND -> GND.
// LED (masing-masing lewat resistor 220 ohm, kaki minus ke GND): merah D25, kuning D26, hijau D27.
// Buzzer aktif: (+) ke D14 tanpa resistor, (-) ke GND. Berbunyi terus selama tutup terbuka.
// Lampu: tutup tertutup = merah, kuning, hijau menyala bergantian satu per satu. Tutup terbuka = hanya hijau.
// Library: ESP32Servo (Arduino IDE > Library Manager).
#include <ESP32Servo.h>

const unsigned long LAMA_BUKA = 3500;  // milidetik, untuk perintah O (dashboard juga mengirim 0 pada detik yang sama)

// Sesuaikan dengan cara servo terpasang. Kalau terbalik, tukar dua angka ini.
const int SUDUT_BUKA = 0;    // di alat ini sudut 0 membuka tutup
const int SUDUT_TUTUP = 90;  // di alat ini sudut 90 menutup tutup

const int LED_MERAH = 25, LED_KUNING = 26, LED_HIJAU = 27;
const int LED[3] = {LED_MERAH, LED_KUNING, LED_HIJAU};
const int BUZZER = 14;
const unsigned long LAMA_LAMPU = 350;  // milidetik tiap lampu menyala saat tutup tertutup

Servo tutup;
bool terbuka = false;
int lampuKe = 0;
unsigned long waktuLampu = 0;
bool otomatis = false;  // true = sedang menunggu menutup otomatis
unsigned long waktuBuka = 0;

void setLampu(bool merah, bool kuning, bool hijau) {
  digitalWrite(LED_MERAH, merah);
  digitalWrite(LED_KUNING, kuning);
  digitalWrite(LED_HIJAU, hijau);
}

void perbaruiLampu() {
  if (terbuka) {
    setLampu(false, false, true);   // terbuka: hanya hijau
    return;
  }
  if (millis() - waktuLampu >= LAMA_LAMPU) {   // tertutup: bergantian merah, kuning, hijau
    waktuLampu = millis();
    setLampu(lampuKe == 0, lampuKe == 1, lampuKe == 2);
    lampuKe = (lampuKe + 1) % 3;
  }
}

void buka() {
  terbuka = true;
  digitalWrite(BUZZER, HIGH);
  setLampu(false, false, true);
  tutup.write(SUDUT_BUKA);
  Serial.println("TERBUKA");
}

void tutupKan() {
  terbuka = false;
  digitalWrite(BUZZER, LOW);
  lampuKe = 0;
  waktuLampu = 0;
  tutup.write(SUDUT_TUTUP);
  Serial.println("TERTUTUP");
}

void setup() {
  Serial.begin(115200);
  for (int i = 0; i < 3; i++) pinMode(LED[i], OUTPUT);
  pinMode(BUZZER, OUTPUT);
  digitalWrite(BUZZER, LOW);
  tutup.attach(18);
  tutupKan();
  Serial.println("Siap. O = buka lalu tutup otomatis, 1 = buka, 0 = tutup.");
}

void loop() {
  perbaruiLampu();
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
