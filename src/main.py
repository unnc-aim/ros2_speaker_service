#!/usr/bin/env python3
"""Entry point for the speaker service node.

Lives outside the ``speaker_service`` package on purpose: the package is a pure
library, and this thin script wires it up to rclpy. CMakeLists.txt installs it as
the ``speaker_service_node`` executable so it runs via
``ros2 run ros2_speaker_service speaker_service_node``.
"""

import rclpy

from speaker_service.node import SpeakerServiceNode


def main(args=None):
    rclpy.init(args=args)
    node = SpeakerServiceNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    except Exception:
        # A signal can tear down the rcl context while spin() is blocked,
        # surfacing as RCLError / ExternalShutdownException. Suppress it only
        # when the context really is gone; re-raise genuine runtime errors.
        if rclpy.ok():
            raise
    finally:
        node.shutdown_worker()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
