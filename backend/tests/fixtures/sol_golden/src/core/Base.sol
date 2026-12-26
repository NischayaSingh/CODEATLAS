// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

abstract contract Base {
    address public keeper;
    bool internal stopped;

    error NotKeeper(address who);

    modifier onlyKeeper() {
        if (msg.sender != keeper) revert NotKeeper(msg.sender);
        _;
    }

    function stop() external onlyKeeper {
        stopped = true;
    }

    function _open() internal view returns (bool) {
        return !stopped;
    }
}
