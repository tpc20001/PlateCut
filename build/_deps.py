# 外面的 app/*.py 可能用到的模組都列在這裡，PyInstaller 才會打包進 PlateCut.exe（熱更新只換 app/*.py，不換 EXE）。
# 多放一些常用的標準函式庫，之後的程式更新想用也不用重做 EXE。
import base64, bisect, collections, concurrent.futures, copy, csv, ctypes, ctypes.wintypes, dataclasses, datetime  # noqa
import email, functools, glob, gzip, hashlib, heapq, hmac, http.client, http.server, importlib, io, itertools, json  # noqa
import logging, math, os, pathlib, queue, random, re, secrets, shutil, socket, socketserver, sqlite3, ssl, statistics, string  # noqa
import struct, subprocess, sys, tempfile, textwrap, threading, time, traceback, typing, unicodedata, webbrowser  # noqa
import urllib.parse, urllib.request, urllib.error, uuid, weakref, zipfile, zlib, py_compile, ast, xml.etree.ElementTree, array, fractions, decimal  # noqa
from PySide6 import QtCore, QtGui, QtWidgets  # noqa
