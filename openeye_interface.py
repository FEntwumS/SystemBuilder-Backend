#!/usr/bin/env python3
"""
This is a placeholder for a description of what this is and what it does.
"""

from open_eye.generator import *
from open_eye.vh_file_creator import create_vh_file_from_envvars
import re
import sys

#So structure is basically:
#   1. Read parameter values from file
#   2. Make Environment variables with values from file
#   3. Run generator script

def parse_parameters(lines):
    """
    Args:
        lines: An iterable of strings, each expected to match
               "parameter KEY = VALUE" (KEY and VALUE can be arbitrary
               substrings; VALUE may itself contain '=' signs).
    Returns:
        A dict mapping KEY -> VALUE for every line that matches the format.
        Lines that don't match are skipped.
    """
    pattern = re.compile(r'^\s*parameter\s+(.+?)\s*=\s*(.*?)\s*,?\s*$')
    result = {}
    for line in lines:
        match = pattern.match(line)
        if match:
            key, value = match.groups()
            result[key.strip()] = value.strip()
    
    print(result)
    return result

def do_stuff(input_file):
    #start by reading input file
    print(input_file)
    lines = []
    try:
        with open(input_file) as f:
            for line in f:
                lines.append(line)
    except ValueError:
        print ("No valid input file found! This should not happen.")
    
    #For now I will just use the .vh file as source of the paramters
    parameters = parse_parameters(lines)
    
    #Set the corresponding envvars
    os.environ.update(parameters)

    os.environ['TOPLEVEL'] = 'OpenEye_FPGA'
    #run the generator as usual
    regmap_path = "../hdl/config/"
    output_path_vh = "../hdl/include/"
    output_path_v = "../hdl/"
    output_path_py = "../hdl/config/"
    
    create_regmap_params_vh_file(regmap_path, output_path_vh, output_path_v, output_path_py)
    
    vh_path_abs = os.path.join(os.getcwd(), output_path_vh)
    v_path_abs = os.path.join(os.getcwd(), output_path_v)
    create_vh_file_from_envvars(file_path_vh = vh_path_abs, file_path_hdl = v_path_abs)
    
if __name__ == "__main__":
    try: 
        in_file = sys.argv[1]
    except:
        print(sys.argv[0])
        print(sys.argv[1])
        exit()        
    
    do_stuff(in_file)