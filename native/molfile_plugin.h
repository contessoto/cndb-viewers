/* Private *source* compatibility for compiling the upstream reader without
 * the VMD SDK. These small structs are ONLY used inside this executable.
 * They do not implement the molfile ABI and must never be loaded by VMD.
 * The worker calls Cndb_Init, never the molfile registration functions. */
#ifndef CNDB_WORKER_MOLFILE_H
#define CNDB_WORKER_MOLFILE_H

typedef struct {
    char name[16], type[16], resname[8], chain[4], segid[8];
    int resid;
    float mass, radius, bfactor, occupancy;
} molfile_atom_t;

typedef struct {
    float *coords;
    double physical_time;
} molfile_timestep_t;

typedef struct {
    const char *name, *prettyname, *type, *author, *filename_extension;
    int majorv, minorv, abiversion, is_reentrant;
    void *(*open_file_read)(const char *, const char *, int *);
    int (*read_structure)(void *, int *, molfile_atom_t *);
    int (*read_bonds)(void *, int *, int **, int **, float **, int **, int *, char ***);
    int (*read_next_timestep)(void *, int, molfile_timestep_t *);
    void (*close_file_read)(void *);
} molfile_plugin_t;

typedef molfile_plugin_t vmdplugin_t;
typedef int (*vmdplugin_register_cb)(void *, vmdplugin_t *);

#define VMDPLUGIN_API
#define MOLFILE_PLUGIN_TYPE "private"
enum {
    vmdplugin_ABIVERSION = 0, VMDPLUGIN_THREADUNSAFE = 0, VMDPLUGIN_SUCCESS = 0,
    MOLFILE_SUCCESS = 0, MOLFILE_EOF = -1, MOLFILE_ERROR = -2,
    MOLFILE_MASS = 1, MOLFILE_RADIUS = 2, MOLFILE_ATOMICNUMBER = 4,
    MOLFILE_BFACTOR = 8, MOLFILE_OCCUPANCY = 16
};
#endif
