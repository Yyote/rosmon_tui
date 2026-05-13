from setuptools import setup, find_packages

setup(
    name="rosmon_tui",
    version="0.1.0",
    description="TUI for monitoring ROS Noetic topics in the terminal",
    packages=find_packages(),
    python_requires=">=3.8",
    install_requires=["textual>=0.41.0"],
    entry_points={
        "console_scripts": [
            "rosmon-tui=rosmon_tui.__main__:main",
        ],
    },
)