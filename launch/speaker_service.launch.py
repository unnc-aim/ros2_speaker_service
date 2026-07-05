"""Launch file for the speaker service node.

Run:
    ros2 launch ros2_speaker_service speaker_service.launch.py
    ros2 launch ros2_speaker_service speaker_service.launch.py log_level:=debug
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    log_level = LaunchConfiguration('log_level')

    declare_log_level = DeclareLaunchArgument(
        'log_level',
        default_value='info',
        choices=['debug', 'info', 'warn', 'error'],
        description='ROS log level for the speaker service node.',
    )

    speaker_node = Node(
        package='ros2_speaker_service',
        executable='speaker_service_node',
        name='speaker_service_node',
        output='screen',
        arguments=['--ros-args', '--log-level', log_level],
    )

    return LaunchDescription([
        declare_log_level,
        speaker_node,
    ])
