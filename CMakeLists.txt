cmake_minimum_required(VERSION 3.8)
project(ros2_speaker_service)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)

# Generate the custom service and message interfaces.
rosidl_generate_interfaces(${PROJECT_NAME}
  "srv/Speaker.srv"
  "msg/SpeakerStatus.msg"
  DEPENDENCIES std_msgs
)

# Install the Python package under src/ as an importable module. The module is
# named `speaker_service` (distinct from the ROS package name) so it does not
# clash with the rosidl-generated `ros2_speaker_service` srv package.
ament_python_install_package(speaker_service PACKAGE_DIR src/speaker_service)

# Install the entry-point script (kept outside the package, under src/) as the
# `speaker_service_node` executable for `ros2 run ros2_speaker_service ...`.
install(PROGRAMS src/main.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME speaker_service_node
)

# Install launch files.
install(DIRECTORY launch
  DESTINATION share/${PROJECT_NAME}
)

ament_export_dependencies(rosidl_default_runtime)

ament_package()
