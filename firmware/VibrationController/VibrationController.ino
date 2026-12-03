#include <Arduino.h>
#include <atomic>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "hardware/gpio.h"
#include "hardware/uart.h"
#include "pico/sync.h"
#include "pico/bootrom.h"
#include "pico/time.h"

constexpr uint Step = 11, Direction = 10, Enable = 12, Heater = 23;
constexpr uint DriverTx = 8, DriverRx = 9;
constexpr uint OtherEnables[] = {7, 2, 15};
constexpr float Tau = 6.28318530718f;
constexpr uint32_t LeaseMs = 3000;
constexpr uint32_t LightPeriodUs = 10000, LightPulseUs = 1000;
constexpr uint32_t JogLeaseUs = 450000;
constexpr int64_t JogUnitsPerStep = 112500000; // Milli-degrees/second times microseconds per 0.1125-degree step
constexpr uint32_t AmplitudeTransitionUs = 100000;
constexpr uint32_t DriverBaud = 40000;
// Adjust for the motor and cooling before rebuilding. IRUN 15 is about 0.89 A RMS
// with 0.11-ohm sense resistors and the voltage range configured below.
constexpr uint32_t DriverRunCurrent = 15;
static_assert(DriverRunCurrent >= 4 && DriverRunCurrent <= 31, "IRUN must be 4-31");
constexpr double StepsPerDegree = 3200.0 / 360.0; // 1.8-degree motor, 16 microsteps
constexpr unsigned SineSize = 512;

struct Settings {
  uint32_t amplitude = 8;  // 1/16 microsteps from the center
  uint32_t period = 2000000; // microseconds
  uint32_t phase = 90000;   // millidegrees
  uint32_t delay = 0;       // microseconds
  uint32_t width = 1000;    // microseconds
  bool strobe = true;
  uint32_t endPeriod = 0; // Zero selects fixed frequency.
  uint32_t sweepUs = 0;
};

struct Control {
  Settings settings;
  uint32_t runId = 0;
  bool light = false;
  int32_t jogRate = 0; // signed milli-degrees per second
  bool running = false;
};

static Control control;
static critical_section_t mailbox;
static std::atomic<bool> ready{false};
static std::atomic<uint32_t> revision{0};
static std::atomic<uint32_t> lastPing{0}, expiredRun{0};
static std::atomic<uint32_t> lastJog{0};
static std::atomic<int32_t> commandedSteps{0};
static std::atomic<uint32_t> currentPeriod{2000000};
static float sineTable[SineSize + 1];

static void publish(const Control &next) {
  critical_section_enter_blocking(&mailbox);
  control = next;
  ++revision;
  critical_section_exit(&mailbox);
}

static void output(uint pin, bool level) {
  gpio_init(pin);
  gpio_put(pin, level);
  gpio_set_dir(pin, GPIO_OUT);
}

// TMC2209 UART uses an LSB-first CRC with polynomial 0x07.
static uint8_t crc(const uint8_t *bytes, size_t count) {
  uint8_t result = 0;
  while (count--) {
    uint8_t value = *bytes++;
    for (int bit = 0; bit < 8; ++bit, value >>= 1) {
      bool feedback = ((result >> 7) ^ value) & 1;
      result <<= 1;
      if (feedback) result ^= 0x07;
    }
  }
  return result;
}

static void driverWrite(uint8_t reg, uint32_t value) {
  uint8_t packet[] = {0xf5, 0, uint8_t(reg | 0x80), uint8_t(value >> 24),
                     uint8_t(value >> 16), uint8_t(value >> 8), uint8_t(value), 0};
  packet[7] = crc(packet, 7);
  uart_write_blocking(uart1, packet, sizeof packet);
  uart_tx_wait_blocking(uart1);
  delayMicroseconds(1000);
}

static unsigned driverReadBytes;

static bool driverRead(uint8_t reg, uint32_t &value) {
  driverReadBytes = 0;
  while (uart_is_readable(uart1)) uart_getc(uart1);
  uint8_t request[] = {0xf5, 0, reg, 0};
  request[3] = crc(request, 3);
  uart_write_blocking(uart1, request, sizeof request);

  // RX can see the outgoing request as well as the driver's reply.
  uint8_t reply[8]{};
  uint32_t start = time_us_32();
  while (time_us_32() - start < 10000) {
    if (!uart_is_readable(uart1)) continue;
    memmove(reply, reply + 1, sizeof reply - 1);
    reply[7] = uart_getc(uart1);
    ++driverReadBytes;
    if (reply[0] == 5 && reply[1] == 0xff && reply[2] == reg &&
        crc(reply, 7) == reply[7]) {
      value = (uint32_t(reply[3]) << 24) | (uint32_t(reply[4]) << 16) |
              (uint32_t(reply[5]) << 8) | reply[6];
      return true;
    }
  }
  return false;
}

static const char *configureDriver() {
  uint32_t initial;
  bool responding = false;
  for (unsigned attempt = 0; attempt < 3 && !responding; ++attempt) responding = driverRead(2, initial);
  if (!responding) return "X driver did not reply. Check that the board has 12-24 V motor power.";
  delayMicroseconds(1000);
  constexpr uint32_t driverMode = 0x000000c4; // SpreadCycle, UART microstep selection, UART enabled
  driverWrite(0x00, driverMode);
  driverWrite(0x10, (6u << 16) | (DriverRunCurrent << 8) | 4u); // IHOLDDELAY=6, IHOLD=4
  driverWrite(0x6c, 0x14010053); // 16 microsteps, interpolation on, TOFF=3
  uint32_t final;
  if (!driverRead(2, final) || final != ((initial + 3) & 255)) {
    return "X driver did not acknowledge all configuration writes.";
  }
  delayMicroseconds(1000);
  uint32_t gconf;
  if (!driverRead(0x00, gconf) || gconf != driverMode) return "Could not verify SpreadCycle configuration.";
  return nullptr;
}

static void status() {
  const Settings &s = control.settings;
  Serial.printf("STATE {\"running\":%s,\"amplitude\":%.6f,\"amplitudeUnit\":\"deg\",\"frequency\":%.12f,"
                "\"phase\":%.3f,\"delay\":%.3f,\"width\":%.3f,\"strobe\":%s,"
                "\"sweep\":%s,\"sweepEnd\":%.12f,\"sweepDuration\":%.3f,\"liveFrequency\":%.6f,"
                "\"jogRate\":%.3f,\"commandedAngle\":%.4f,\"light\":%s}\n",
                control.running ? "true" : "false", s.amplitude / StepsPerDegree,
                1000000.0 / s.period, s.phase / 1000.0, s.delay / 1000.0,
                s.width / 1000.0, s.strobe ? "true" : "false",
                s.endPeriod ? "true" : "false", 1000000.0 / (s.endPeriod ? s.endPeriod : s.period),
                s.sweepUs / 1000000.0, 1000000.0 / (control.running ? currentPeriod.load() : s.period),
                control.jogRate / 1000.0, commandedSteps.load(std::memory_order_relaxed) / StepsPerDegree,
                control.light ? "true" : "false");
}

static bool sameStrobe(const Settings &a, const Settings &b) {
  return a.phase == b.phase && a.delay == b.delay && a.width == b.width &&
         a.strobe == b.strobe;
}

static void stop() {
  Control next = control;
  next.running = false;
  next.light = false;
  next.jogRate = 0;
  publish(next);
}

static bool prepareDriver() {
  if (const char *error = configureDriver()) {
    Serial.printf("ERR %s (UART RX bytes: %u)\n", error, driverReadBytes);
    return false;
  }
  return true;
}

static void command(char *line) {
  if (!strcmp(line, "GET") || !strcmp(line, "PING")) {
    lastPing = time_us_32();
    status();
    return;
  }
  if (!strcmp(line, "BOOTSEL") && !control.running && !control.jogRate && !control.light) {
    reset_usb_boot(0, 0);
  }
  if (!strcmp(line, "STOP")) {
    stop();
    status();
    return;
  }
  if (!strcmp(line, "START")) {
    if (!control.running) {
      if (!control.jogRate && !prepareDriver()) return;
      Control next = control;
      ++next.runId;
      next.running = true;
      lastPing = time_us_32();
      currentPeriod = next.settings.period;
      publish(next);
    }
    status();
    return;
  }
  if (!strcmp(line, "LIGHT 0") || !strcmp(line, "LIGHT 1")) {
    Control next = control;
    next.light = line[6] == '1';
    lastPing = time_us_32();
    publish(next);
    status();
    return;
  }
  if (!strncmp(line, "JOG ", 4)) {
    char *end;
    double degreesPerSecond = strtod(line + 4, &end);
    if (end == line + 4 || *end || !isfinite(degreesPerSecond) || fabs(degreesPerSecond) > 3600) {
      Serial.println("ERR JOG requires a signed speed up to 3600 degrees/second.");
      return;
    }
    int32_t rate = lround(degreesPerSecond * 1000);
    if (rate && !control.running && !control.jogRate && !prepareDriver()) return;
    lastJog = time_us_32();
    if (rate != control.jogRate) {
      Control next = control;
      next.jogRate = rate;
      publish(next);
    }
    status();
    return;
  }
  if (strncmp(line, "SET ", 4)) {
    Serial.println("ERR Use GET, PING, START, STOP, LIGHT 0/1, JOG speed or SET amplitude frequency phase delay width strobe.");
    return;
  }

  double v[8]{};
  char *cursor = line + 3;
  unsigned count = 0;
  while (*cursor && count < 8) {
    if (*cursor != ' ' && *cursor != '\t') break;
    while (*cursor == ' ' || *cursor == '\t') ++cursor;
    if (!*cursor) break;
    char *end;
    double value = strtod(cursor, &end);
    if (cursor == end || !isfinite(value)) break;
    v[count++] = value;
    cursor = end;
  }
  while (*cursor == ' ' || *cursor == '\t') ++cursor;
  if (*cursor || (count != 6 && count != 8)) {
    Serial.println("ERR SET amplitude frequency phase delay width strobe [endHz durationSeconds]");
    return;
  }
  if (v[0] < 0.1125 || v[0] > 360 || v[1] < 0.05 || v[1] > 1000000 ||
      v[2] < 0 || v[2] > 360 || v[3] < 0 || v[3] > 5000 ||
      v[4] < 0.05 || v[4] > 500 || (v[5] != 0 && v[5] != 1) ||
      (count == 8 && (v[6] < 0.05 || v[6] > 1000000 || v[7] < 0.1 || v[7] > 600))) {
    Serial.println("ERR Setting outside the supported range.");
    return;
  }

  Settings s{uint32_t(lround(v[0] * StepsPerDegree)), uint32_t(lround(1000000 / v[1])),
             uint32_t(lround(v[2] * 1000)) % 360000,
             uint32_t(lround(v[3] * 1000)), uint32_t(lround(v[4] * 1000)), v[5] == 1};
  if (count == 8) {
    s.endPeriod = lround(1000000 / v[6]);
    s.sweepUs = lround(v[7] * 1000) * 1000;
  }
  uint32_t shortestPeriod = s.endPeriod ? min(s.period, s.endPeriod) : s.period;
  if (s.strobe && s.width >= shortestPeriod) {
    Serial.println("ERR Strobe pulse width must be shorter than the shortest cycle.");
    return;
  }
  Control next = control;
  next.settings = s;
  publish(next);
  status();
}

void setup() {
  output(Enable, true);
  for (uint pin : OtherEnables) output(pin, true);
  output(Step, false);
  output(Direction, false);
  output(Heater, false);
  uart_init(uart1, DriverBaud);
  gpio_set_function(DriverTx, GPIO_FUNC_UART);
  gpio_pull_up(DriverRx);
  gpio_set_function(DriverRx, GPIO_FUNC_UART);
  for (unsigned i = 0; i <= SineSize; ++i) sineTable[i] = sinf(Tau * i / SineSize);
  critical_section_init(&mailbox);
  Serial.begin(115200);
  ready = true;
}

void loop() {
  static char input[128];
  static size_t length = 0;
  static bool overflow = false;
  if (((control.running || control.jogRate || control.light) && !Serial) ||
      ((control.running || control.light) && time_us_32() - lastPing.load() >= LeaseMs * 1000) ||
      (control.running && control.runId == expiredRun.load())) {
    stop();
  }
  if (control.jogRate && time_us_32() - lastJog.load() >= JogLeaseUs) {
    Control next = control;
    next.jogRate = 0;
    publish(next);
  }
  for (int count = 0; count < 64 && Serial.available(); ++count) {
    int c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      if (overflow) Serial.println("ERR Command too long.");
      else if (length) {
        input[length] = 0;
        command(input);
      }
      length = 0;
      overflow = false;
    } else if (c < 32 && c != '\t') {
      overflow = true;
    } else if (!overflow) {
      if (length == sizeof input - 1) overflow = true;
      else input[length++] = char(c);
    }
  }
  if (!Serial) {
    length = 0;
    overflow = false;
  }
}

void setup1() {}

struct Cycle {
  uint64_t start = 0;
  uint32_t period = 0;

  // Frequency changes on rising center crossings to preserve phase through the sweep.
  bool advance(uint64_t time, const Settings &s, uint64_t sweepStart) {
    if (time < start + period) return false;
    while (time >= start + period) {
      start += period;
      if (!s.endPeriod || start >= sweepStart + s.sweepUs) {
        period = s.endPeriod ? s.endPeriod : s.period;
        start += ((time - start) / period) * period;
        break;
      }
      if (start < sweepStart) {
        uint64_t latest = min(time, sweepStart - 1);
        start += ((latest - start) / period) * period;
      } else {
        float fraction = float(start - sweepStart) / s.sweepUs;
        float frequency = (1.0f - fraction) * (1000000.0f / s.period)
                          + fraction * (1000000.0f / s.endPeriod);
        period = max(1u, uint32_t(1000000.0f / frequency + 0.5f));
      }
    }
    return true;
  }
};

void loop1() {
  if (!ready) return;
  static Control active;
  static uint32_t seenRevision = 0;
  static Cycle motionCycle, flashCycle;
  static uint64_t epoch, settledAt, sweepStart, flashEarliest, flashOff, nextStep, directionReady;
  static uint64_t amplitudeChangedAt, nextLight;
  static float amplitudeFrom, amplitudeTo;
  static bool flashFired;
  static uint32_t phaseOffset;
  static float samplesPerUs, rampPerUs;
  static uint32_t rampDuration;
  static int64_t position = 0, center = 0, jogRemainder = 0;
  static uint64_t jogTick;
  static bool driveEnabled = false;
  static bool direction = false, illuminated = false;
  uint64_t now = time_us_64();
  if (seenRevision != revision.load()) {
    critical_section_enter_blocking(&mailbox);
    Control next = control;
    seenRevision = revision.load();
    critical_section_exit(&mailbox);
    now = time_us_64();
    bool starting = next.running && (!active.running || next.runId != active.runId);
    const Settings &previous = active.settings;
    const Settings &incoming = next.settings;
    bool timingChanged = !starting && next.running &&
                         (incoming.period != previous.period || incoming.endPeriod != previous.endPeriod ||
                          incoming.sweepUs != previous.sweepUs);
    if (starting) {
      epoch = now + 2000;  // Allow the driver to energize at the current position.
      motionCycle = {epoch, next.settings.period};
      nextStep = epoch;
      rampDuration = max(next.settings.period, uint32_t(1000000));
      settledAt = epoch + rampDuration;
      sweepStart = settledAt;
      amplitudeFrom = amplitudeTo = incoming.amplitude;
      amplitudeChangedAt = now;
      samplesPerUs = float(SineSize) / next.settings.period;
      rampPerUs = 1.0f / rampDuration;
      center = position;
    }
    if (timingChanged) {
      // Keep the fractional phase when adopting a different period.
      uint64_t effectiveTime = max(now, epoch);
      motionCycle.advance(effectiveTime, previous, sweepStart);
      uint64_t offset = (effectiveTime - motionCycle.start) * incoming.period / motionCycle.period;
      motionCycle = {effectiveTime - offset, incoming.period};
      samplesPerUs = float(SineSize) / incoming.period;
      sweepStart = max(effectiveTime, settledAt);
      currentPeriod = incoming.period;
    }
    if (!starting && next.running && incoming.amplitude != previous.amplitude) {
      uint32_t age = min(uint64_t(AmplitudeTransitionUs), now - amplitudeChangedAt);
      amplitudeFrom += (amplitudeTo - amplitudeFrom) * (float(age) / AmplitudeTransitionUs);
      amplitudeTo = incoming.amplitude;
      amplitudeChangedAt = now;
    }
    if (next.light != active.light) {
      gpio_put(Heater, false);
      illuminated = false;
      nextLight = now;
    }
    if (!next.light && (active.light || starting || timingChanged || !next.running ||
                       !sameStrobe(incoming, previous))) {
      gpio_put(Heater, false);
      illuminated = false;
      const Settings &s = next.settings;
      if (next.running) {
        flashCycle = motionCycle;
        flashEarliest = max(now, settledAt);
        phaseOffset = uint64_t(s.phase) * flashCycle.period / 360000;
        flashFired = false;
      }
    }
    if (!next.running && active.running) {
      center = position;
      jogRemainder = 0;
    }
    if (next.jogRate != active.jogRate) jogTick = now;
    active = next;
  }
  uint32_t ping = lastPing.load();
  bool expired = time_us_32() - ping >= LeaseMs * 1000;
  if (active.running && (active.runId == expiredRun.load() || expired)) {
    gpio_put(Heater, false);
    gpio_put(Enable, true);
    driveEnabled = false;
    illuminated = false;
    expiredRun = active.runId;
    return;
  }
  if (illuminated && now >= flashOff) {
    gpio_put(Heater, false);
    illuminated = false;
  }
  if (active.light) {
    if (expired) {
      gpio_put(Heater, false);
      illuminated = false;
    } else if (now >= nextLight) {
      uint64_t fire = nextLight + ((now - nextLight) / LightPeriodUs) * LightPeriodUs;
      nextLight = fire + LightPeriodUs;
      if (now - fire < LightPulseUs) {
        gpio_put(Heater, true);
        illuminated = true;
        flashOff = fire + LightPulseUs;
      }
    }
  }
  uint32_t jogPing = lastJog.load();
  bool jogging = active.jogRate && time_us_32() - jogPing < JogLeaseUs;
  bool enabled = active.running || jogging;
  if (enabled != driveEnabled) {
    gpio_put(Enable, !enabled);
    driveEnabled = enabled;
    if (enabled) nextStep = max(nextStep, now + 2000);
  }
  if (!enabled) {
    center = position;
    jogRemainder = 0;
    return;
  }
  if (jogging) {
    jogRemainder += int64_t(active.jogRate) * uint32_t(now - jogTick);
    if (jogRemainder >= JogUnitsPerStep || jogRemainder <= -JogUnitsPerStep) {
      int64_t wholeSteps = jogRemainder / JogUnitsPerStep;
      center += wholeSteps;
      jogRemainder -= wholeSteps * JogUnitsPerStep;
    }
  }
  jogTick = now;
  int64_t target = center;
  if (active.running && now >= epoch) {
    const Settings &s = active.settings;
    // Follow the same cycle timeline on a delayed clock so long delays remain phase-aligned.
    if (!active.light && s.strobe && now >= flashEarliest + s.delay) {
      uint64_t delayedTime = now - s.delay;
      if (flashCycle.advance(delayedTime, s, sweepStart)) {
        phaseOffset = uint64_t(s.phase) * flashCycle.period / 360000;
        flashFired = false;
      }
      uint64_t crossing = flashCycle.start + phaseOffset;
      if (!flashFired && crossing >= flashEarliest && delayedTime >= crossing) {
        flashFired = true;
        if (delayedTime - crossing < s.width) {
          gpio_put(Heater, true);
          illuminated = true;
          flashOff = now + s.width;
        }
      }
    }

    if (motionCycle.advance(now, s, sweepStart)) {
      samplesPerUs = float(SineSize) / motionCycle.period;
      if (s.endPeriod && currentPeriod.load() != motionCycle.period) currentPeriod = motionCycle.period;
    }
    float sample = float(now - motionCycle.start) * samplesPerUs;
    unsigned index = min(unsigned(sample), SineSize - 1);
    float sine = sineTable[index] + (sample - index) * (sineTable[index + 1] - sineTable[index]);
    if (now - epoch < rampDuration) {
      float ramp = float(uint32_t(now - epoch)) * rampPerUs;
      sine *= ramp * ramp * (3.0f - 2.0f * ramp);
    }
    float amplitude = amplitudeTo;
    uint64_t amplitudeAge = now - amplitudeChangedAt;
    if (amplitudeAge < AmplitudeTransitionUs) {
      amplitude = amplitudeFrom + (amplitudeTo - amplitudeFrom) * (float(uint32_t(amplitudeAge)) / AmplitudeTransitionUs);
    }
    float displacement = amplitude * sine;
    target += int(displacement + (displacement < 0 ? -0.5f : 0.5f));
  }
  if (target == position) return;
  bool forward = target > position;
  if (forward != direction) {
    gpio_put(Direction, !forward);
    direction = forward;
    directionReady = now + 3;
  }
  if (now < nextStep || now < directionReady) return;
  gpio_put(Step, true);
  busy_wait_us_32(3);
  gpio_put(Step, false);
  nextStep = time_us_64() + 3;
  position += forward ? 1 : -1;
  commandedSteps.store(int32_t(position), std::memory_order_relaxed);
}
