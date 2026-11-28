"""Per-user Windows DPAPI protection for imported brokerage records."""
import base64
import ctypes
from ctypes import wintypes
import os

PREFIX='dpapi:'

class Blob(ctypes.Structure):
    _fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]

def transform(value, protect):
    crypt=ctypes.WinDLL('crypt32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    call=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    call.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,
                   ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    call.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p]
    kernel.LocalFree.restype=ctypes.c_void_p
    backing=ctypes.create_string_buffer(value)
    input_blob=Blob(len(value),ctypes.cast(backing,ctypes.POINTER(ctypes.c_ubyte)))
    output=Blob()
    if not call(ctypes.byref(input_blob),None,None,None,None,1,ctypes.byref(output)):
        raise OSError(ctypes.get_last_error(),'Windows DPAPI could not access the brokerage record')
    try:
        return ctypes.string_at(output.data,output.size)
    finally:
        kernel.LocalFree(output.data)

def seal(value):
    if os.name!='nt':
        return value
    return PREFIX+base64.b64encode(transform(value.encode('utf-8'),True)).decode('ascii')

def unseal(value):
    if not value.startswith(PREFIX):
        return value
    if os.name!='nt':
        raise ValueError('Open protected records under the original Windows account')
    return transform(base64.b64decode(value[len(PREFIX):],validate=True),False).decode('utf-8')
