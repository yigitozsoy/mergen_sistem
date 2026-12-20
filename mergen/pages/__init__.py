"""Sekmeler (soldaki çubukta bu sırayla)."""
from .cleanup import CleanupPage
from .desk import DeskPage
from .device import DevicePage
from .devices import DevicesPage
from .doctor import DoctorPage
from .fix import FixPage
from .health import HealthPage
from .home import HomePage
from .network import NetworkPage
from .performance import PerformancePage
from .processes import ProcessesPage
from .programs import ProgramsPage
from .security import SecurityPage
from .sensors import SensorsPage
from .system import SystemPage
from .tweaks import TweaksPage

PAGES = [HomePage, SystemPage, DoctorPage, SecurityPage, FixPage, NetworkPage, ProgramsPage, DevicesPage, DeskPage, SensorsPage, PerformancePage, ProcessesPage, HealthPage, CleanupPage, DevicePage, TweaksPage]
