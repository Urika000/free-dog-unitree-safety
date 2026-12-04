// Offline comparison against Unitree's internal LowCmd serializer.
// Build against the pinned official SDK. The result uses plain CRC.
#include <cstdio>

#include "unitree_legged_sdk/comm.h"
#include "unitree_legged_sdk/safety.h"

namespace UNITREE_LEGGED_SDK {
struct LowCmd_refine {
    unsigned char bytes[614];
};
void refineCmd(LowCmd_refine&, LowCmd&);
}

int main(int argc, char** argv) {
    if (argc != 2) {
        return 2;
    }
    using namespace UNITREE_LEGGED_SDK;
    LowCmd command{};
    command.head = {0xfe, 0xef};
    command.levelFlag = 0xff;
    command.bandWidth = 0xc03a;
    for (unsigned i = 0; i < command.motorCmd.size(); ++i) {
        auto& motor = command.motorCmd[i];
        motor.mode = 10;
        motor.q = i < 12 ? 100.0f : PosStopF;
        motor.dq = i < 12 ? 0.125f : VelStopF;
        if (i < 12) {
            motor.tau = -0.123f;
            motor.Kp = 40.57f;
            motor.Kd = 2.37f;
        }
    }

    Safety safety(LeggedType::Go1);
    safety.PositionLimit(command);
    LowCmd_refine refined{};
    refineCmd(refined, command);
    FILE* file = std::fopen(argv[1], "wb");
    if (!file) {
        return 1;
    }
    const auto written = std::fwrite(refined.bytes, 1, sizeof(refined.bytes), file);
    return std::fclose(file) || written != sizeof(refined.bytes);
}
