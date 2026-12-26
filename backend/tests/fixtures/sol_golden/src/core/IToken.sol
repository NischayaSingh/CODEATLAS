// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IToken {
    function move(address from, address to, uint256 amount) external returns (bool);
}
