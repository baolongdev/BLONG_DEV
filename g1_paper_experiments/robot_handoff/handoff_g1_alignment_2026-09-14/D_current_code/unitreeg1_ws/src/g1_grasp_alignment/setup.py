from setuptools import find_packages, setup

package_name = "g1_grasp_alignment"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/config", ["config/grasp_profiles.yaml"]),
        ("share/" + package_name + "/launch", [
            "launch/grasp_alignment_dry_run.launch.py",
            "launch/grasp_alignment_standalone.launch.py",
        ]),
    ],
    install_requires=["setuptools"],
    tests_require=["pytest"],
    zip_safe=True,
    maintainer="HeinekenRobot maintainers",
    maintainer_email="maintainer@example.com",
    description="Discrete grasp-stance alignment controller for Unitree G1.",
    license="Apache-2.0",
    entry_points={"console_scripts": [
        "grasp_alignment_node = g1_grasp_alignment.node:main",
        "grasp_align = g1_grasp_alignment.align_client:main",
        "grasp_pose_calibrate = g1_grasp_alignment.pose_calibrate:main",
        "grasp_primitive_trial = g1_grasp_alignment.primitive_trial:main",
    ]},
)
