cmake_minimum_required(VERSION 3.8)
project(ros2_speaker_service)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)
find_package(rosidl_default_generators REQUIRED)

# Generate the custom service interface.
rosidl_generate_interfaces(${PROJECT_NAME}
  "srv/Speaker.srv"
)

# Install the Python package under src/ as an importable module. The module is
# named `speaker_service` (distinct from the ROS package name) so it does not
# clash with the rosidl-generated `ros2_speaker_service` srv package.
ament_python_install_package(speaker_service PACKAGE_DIR src/speaker_service)

# Generate a thin console entry point so the node runs via
# `ros2 run ros2_speaker_service speaker_service_node`.
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/speaker_service_node"
"#!/usr/bin/env python3
from speaker_service.main import main

if __name__ == '__main__':
    main()
")
install(PROGRAMS "${CMAKE_CURRENT_BINARY_DIR}/speaker_service_node"
  DESTINATION lib/${PROJECT_NAME}
)

ament_export_dependencies(rosidl_default_runtime)

ament_package()
