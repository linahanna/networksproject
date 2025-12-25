#!/bin/bash



set -e


if [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS_TYPE="linux"
elif [[ "$OSTYPE" == "darwin"* ]]; then
    OS_TYPE="macos"
else
    OS_TYPE="windows"
fi

echo "Detected OS: $OS_TYPE"
echo ""

# Install dependencies based on OS
case $OS_TYPE in
    linux)
        echo "Installing Linux dependencies..."
        
        if ! command -v tc &> /dev/null; then
            echo "  Installing iproute2 (for tc/netem)..."
            sudo apt update
            sudo apt install -y iproute2
        else
            echo "iproute2 already installed"
        fi
        
        if ! command -v python3 &> /dev/null; then
            echo "Installing Python3..."
            sudo apt install -y python3 python3-pip
        else
            echo "Python3 already installed"
        fi
        ;;
    
    macos)
        echo "Installing macOS dependencies..."
        
        if ! command -v python3 &> /dev/null; then
            echo "  Installing Python3..."
            brew install python3
        else
            echo "Python3 already installed"
        fi
        
        echo "  Note: netem not available on macOS"
        echo "  Consider running tests on Linux/WSL for network impairment"
        ;;
    
    windows)
        echo "Windows detected"
        echo "  For testing with network impairment, use WSL2"
        echo "  From PowerShell (as Administrator):"
        echo "    wsl --install Ubuntu-22.04"
        echo "  Then from WSL bash:"
        echo "    sudo apt install -y python3 python3-pip iproute2"
        ;;
esac

echo ""
echo "Installing Python dependencies..."

# Install Python packages
pip3 install -q psutil 2>/dev/null && echo "psutil installed" || echo "Could not install psutil"
pip3 install -q numpy 2>/dev/null && echo " numpy installed" || echo "Could not install numpy"

echo ""
echo "Creating test directories..."
mkdir -p test_results
mkdir -p test_results/baseline
mkdir -p test_results/loss_2pct
mkdir -p test_results/loss_5pct

echo " Test directories created"

echo ""
echo "Making scripts executable..."
chmod +x run_all_tests.sh 2>/dev/null && echo "  run_all_tests.sh" || true
chmod +x setup_testing.sh 2>/dev/null && echo "  setup_testing.sh" || true

echo ""
echo "Setup Complete!"
echo ""

