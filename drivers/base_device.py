"""真实设备共用的连接生命周期。"""

from abc import ABC, abstractmethod
from typing import Optional


class DeviceConnectionError(RuntimeError):
    """设备设置、连接或通讯失败。"""


class BaseDevice(ABC):
    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """设备通讯状态。"""

    @abstractmethod
    def connect(self) -> Optional[str]:
        """初始化设备连接。"""

    @abstractmethod
    def disconnect(self) -> None:
        """释放连接资源。"""

    def close(self) -> None:
        self.disconnect()
